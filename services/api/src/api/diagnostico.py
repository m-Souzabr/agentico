"""Diagnóstico da carteira: liga o que o banco sabe de cada cliente ao motor de cálculo.

Nenhum modelo de IA participa: o resultado guarda só totais e textos feitos aqui.
"""

import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from banco import diagnostico as dados
from banco import workflows as wf
from banco.importacoes import NumerosDoMes
from banco.regras import Regra as RegraDoBanco
from banco.regras import RegraNaoEncontrada, regra_vigente
from calculo.motor import arredondar, calcular
from calculo.regras import Regra, Regras

log = logging.getLogger(__name__)

MESES_DE_BASE = 12


class SemEstimativa(Exception):
    """Falta um dado ou uma regra. A mensagem diz o que fazer e vai para a tela."""


@dataclass
class _Base:
    """Médias mensais de um cliente e o que se sabe da qualidade delas."""

    receita: Decimal
    compras: Decimal
    ultimo: date
    confianca: str
    ressalvas: list[str] = field(default_factory=list)
    pis_cofins_no_das: Decimal | None = None


def _media(valores: list[Decimal]) -> Decimal:
    return arredondar(sum(valores, Decimal(0)) / len(valores))


def _meses(n: int) -> str:
    return f"{n} {'mês' if n == 1 else 'meses'}"


def _base(meses: list[NumerosDoMes], tem_balancete: bool) -> _Base:
    if not any(m.compras is not None for m in meses):
        raise SemEstimativa(
            "O balancete foi enviado, mas os números dele não foram lidos: importe-o do Domínio"
            if tem_balancete
            else "Falta o balancete"
        )
    ultimo = max(m.competencia for m in meses)
    recentes = [m for m in meses if _distancia(m.competencia, ultimo) < MESES_DE_BASE]
    receitas = [m.receita for m in recentes if m.receita is not None]
    compras = [m.compras for m in recentes if m.compras is not None]
    if not receitas or not compras:
        raise SemEstimativa("Falta um balancete dos últimos 12 meses com receita e compras")
    ressalvas = [f"Base: {_meses(len(receitas))} de receita e {_meses(len(compras))} de compras."]
    aproximado = any("compras" in m.detalhes.get("aproximados", []) for m in recentes)
    if aproximado:
        ressalvas.append("As compras foram estimadas pelas contas do balancete.")
    if any(m.detalhes.get("fecha") is False for m in recentes):
        ressalvas.append("Há balancete que não fecha.")
    menor = min(len(receitas), len(compras))
    confianca = (
        "alta" if menor == MESES_DE_BASE and len(ressalvas) == 1 else "media" if menor >= 3 else "baixa"
    )
    das = [m.detalhes["das"] for m in recentes if m.detalhes.get("das")]
    declarada = sum((Decimal(d["receita"]) for d in das), Decimal(0))
    pis_cofins = sum((Decimal(d["debitos"].get(t, "0")) for d in das for t in ("PIS", "COFINS")), Decimal(0))
    parte = (pis_cofins / declarada).quantize(Decimal("0.000001")) if declarada else None
    return _Base(_media(receitas), _media(compras), ultimo, confianca, ressalvas, parte)


def _distancia(antes: date, depois: date) -> int:
    return (depois.year - antes.year) * 12 + depois.month - antes.month


@dataclass
class _Calculo:
    con: psycopg.Connection
    escritorio_id: UUID
    periodo: date
    prazo_da_opcao: date | None
    respostas: dict[str, str]
    pelas_notas: dict[UUID, Decimal]
    numeros: dict[UUID, list[NumerosDoMes]]
    com_balancete: set[UUID]
    usadas: dict[str, dict[str, str]] = field(default_factory=dict)

    def regras(self, cliente: UUID, pedidas: list[tuple[str, str, date]]) -> Regras:
        achadas: list[RegraDoBanco] = []
        faltam: list[str] = []
        for tributo, chave, em in pedidas:
            try:
                achadas.append(regra_vigente(self.con, self.escritorio_id, tributo, chave, em, cliente))
            except RegraNaoEncontrada:
                faltam.append(f"{tributo} {chave} em {em:%m/%Y}")
        if faltam:
            raise SemEstimativa("Falta regra revisada na tabela fiscal: " + "; ".join(faltam))
        for r in achadas:
            self.usadas[r.versao] = {"tributo": r.tributo, "chave": r.chave, "versao": r.versao}
        return Regras(
            Regra(r.tributo.lower(), r.chave, r.valor, "fracao" if r.unidade == "fator" else r.unidade,
                  r.vigencia_inicio, r.vigencia_fim, r.norma, r.versao)
            for r in achadas
        )  # fmt: skip

    def item(self, c: dados.ClienteDaCarteira) -> dict[str, Any]:
        """O resumo de um cliente. Uma falha fica nele e não derruba os outros."""
        regime = c.regime or self.respostas.get(f"{dados.REGIME}{c.id}")
        prazo = self.prazo_da_opcao if regime == "simples" else self.periodo
        item: dict[str, Any] = {
            "cliente_id": str(c.id), "nome": c.nome, "regime": regime,
            "prazo": prazo.isoformat() if prazo else None,
            "valor": None, "confianca": None, "ressalvas": [], "memoria": [],
        }  # fmt: skip
        try:
            with self.con.transaction():
                return item | self._estimar(c, regime)
        except SemEstimativa as e:
            return item | {"situacao": "sem_estimativa", "motivo": str(e)}
        except Exception:
            log.exception("Falha no diagnóstico do cliente %s", c.id)
            return item | {"situacao": "falhou", "motivo": "Não foi possível calcular este cliente"}

    def _estimar(self, c: dados.ClienteDaCarteira, regime: str | None) -> dict[str, Any]:
        if regime is None:
            raise SemEstimativa("Falta o regime tributário")
        base = _base(self.numeros.get(c.id, []), c.id in self.com_balancete)
        novas = [("CBS", "aliquota", self.periodo), ("IBS", "aliquota", self.periodo)]
        entrada: dict[str, Any] = {
            "fato_gerador": self.periodo.isoformat(),
            "receita_media": str(base.receita), "compras_media": str(base.compras),
        }  # fmt: skip
        ressalvas = [*base.ressalvas, "Supõe crédito sobre todas as compras e nenhuma redução de alíquota."]
        if regime == "simples":
            parte, origem = self._parte_empresas(c.id)
            if base.pis_cofins_no_das is None:
                raise SemEstimativa("Falta o extrato do PGDAS-D, que mostra o PIS e a Cofins dentro do DAS")
            entrada |= {
                "operacao": "diagnostico.simples", "parte_empresas": str(parte),
                "pis_cofins_no_das": str(base.pis_cofins_no_das),
            }  # fmt: skip
            regras = self.regras(c.id, novas)
            ressalvas += [origem, "Supõe que toda empresa compradora aproveita o crédito."]
        else:
            entrada |= {
                "operacao": "diagnostico.regime_normal", "regime": regime,
                "fato_gerador_atual": base.ultimo.isoformat(),
            }  # fmt: skip
            chave = f"{regime}.aliquota"
            regras = self.regras(c.id, [*novas, ("PIS", chave, base.ultimo), ("COFINS", chave, base.ultimo)])
        r = calcular(entrada, regras)
        impacto = arredondar(r.saidas["impacto"])
        if regime == "simples":
            # Se sair não compensa, ficar no DAS não muda nada: não há valor em jogo.
            situacao = "decidir" if impacto > 0 else "sem_mudanca"
            motivo = (
                "Recolher CBS e IBS fora do DAS pode valer a pena"
                if impacto > 0
                else "Ficar no DAS é melhor nesta estimativa"
            )
            valor = max(impacto, Decimal(0))
        else:
            situacao = "ganha" if impacto > 0 else "perde" if impacto < 0 else "sem_mudanca"
            motivo = {
                "ganha": "Paga menos com CBS e IBS do que hoje com PIS e Cofins",
                "perde": "Paga mais com CBS e IBS do que hoje com PIS e Cofins",
                "sem_mudanca": "Nada muda nesta estimativa",
            }[situacao]
            valor = impacto
        return {
            "situacao": situacao, "motivo": motivo, "valor": str(valor), "confianca": base.confianca,
            "ressalvas": ressalvas,
            "memoria": [{"descricao": m.descricao, "formula": m.formula, "valor": str(m.valor)}
                        for m in r.memoria.linhas],
        }  # fmt: skip

    def _parte_empresas(self, cliente: UUID) -> tuple[Decimal, str]:
        if cliente in self.pelas_notas:
            parte = self.pelas_notas[cliente].quantize(Decimal("0.0001"))
            return parte, f"Vendas a empresas pelas notas: {parte:.0%}."
        resposta = self.respostas.get(f"{dados.COMPRADOR}{cliente}", "nao_sei")
        if resposta not in dados.PARTE_EMPRESAS:
            raise SemEstimativa("Falta saber quem compra: importe as notas ou responda na etapa Completar")
        parte = dados.PARTE_EMPRESAS[resposta]
        return parte, f"Vendas a empresas pela sua resposta: {parte:.0%}."


def calcular_impacto(ctx: wf.ContextoEtapa) -> wf.Resultado:
    """Etapa 3: estima cada cliente e sugere a ordem."""
    con, a = ctx.con, ctx.andamento
    respostas = dados.respostas(con, a.id)
    periodo = date.fromisoformat(f"{respostas['periodo']}-01")
    calculo = _Calculo(
        con, a.escritorio_id, periodo, dados.prazo_da_opcao(con), respostas,
        dados.parte_vendida_a_empresas(con), dados.numeros(con), dados.com_balancete(con),
    )  # fmt: skip
    carteira = dados.clientes(con)
    itens = dados.ordenar([calculo.item(c) for c in carteira], periodo)
    dados.descartar_ordem_antiga(con, a.id, {i["cliente_id"] for i in itens})
    prazo = calculo.prazo_da_opcao
    return wf.Resultado(
        dados={
            "periodo": periodo.isoformat(),
            "prazo_da_opcao": prazo.isoformat() if prazo else None,
            "clientes": itens,
        },
        arquivos=dados.arquivos_usados(con, [c.id for c in carteira]),
        regras=[calculo.usadas[k] for k in sorted(calculo.usadas)],
    )


wf.registrar_etapa("diagnostico", 1, dados.reunir)
wf.registrar_etapa("diagnostico", 3, calcular_impacto)
