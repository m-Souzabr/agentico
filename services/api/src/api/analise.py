"""Análise da carteira: quem é mais impactado, por quê e o que fazer.

Liga o que o banco sabe de cada cliente ao motor de cálculo. Nenhum modelo de IA participa: todo
número sai do motor, com regra revisada, e todo texto é escrito aqui. É refeita a cada consulta,
então muda sozinha quando chega arquivo novo ou uma regra é revisada.
"""

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from banco import abrir_sessao, classificacao
from banco import diagnostico as dados
from banco.importacoes import NumerosDoMes
from banco.regras import Regra as RegraDoBanco
from banco.regras import RegraNaoEncontrada, regra_vigente
from calculo.motor import arredondar, calcular
from calculo.regras import Regra, Regras

log = logging.getLogger(__name__)

MESES_DE_BASE = 12
MAIS_IMPACTADOS = 5
PRAZO_PROXIMO = timedelta(days=90)

# Na ordem em que a tela mostra.
MOTIVOS = ("atencao", "impacto", "preco", "regime", "revisao", "dados")

# Exigido em docs/fiscal/inicio-cbs-ibs.md. Sai quando o Plenário decidir (#18).
INICIO_EM_ABERTO = "A data de início da CBS e do IBS ainda depende de confirmação do Plenário do STF."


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


def brl(valor: Decimal | str) -> str:
    v = arredondar(Decimal(valor))
    texto = f"{abs(v):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{'−' if v < 0 else ''}R$ {texto}"


def pct(valor: Decimal | str) -> str:
    return f"{Decimal(valor) * 100:.2f}%".replace(".", ",")


def _media(valores: list[Decimal]) -> Decimal:
    return arredondar(sum(valores, Decimal(0)) / len(valores))


def _meses(n: int) -> str:
    return f"{n} {'mês' if n == 1 else 'meses'}"


def _distancia(antes: date, depois: date) -> int:
    return (depois.year - antes.year) * 12 + depois.month - antes.month


def _base(meses: list[NumerosDoMes], tem_balancete: bool) -> _Base:
    if not any(m.compras is not None for m in meses):
        raise SemEstimativa(
            "O balancete foi enviado, mas as compras não foram lidas"
            if tem_balancete
            else "Falta o balancete"
        )
    ultimo = max(m.competencia for m in meses)
    recentes = [m for m in meses if _distancia(m.competencia, ultimo) < MESES_DE_BASE]
    receitas = [m.receita for m in recentes if m.receita is not None]
    compras = [m.compras for m in recentes if m.compras is not None]
    if not receitas or not compras:
        raise SemEstimativa("Falta um balancete dos últimos 12 meses com receita e compras")
    if _media(receitas) <= 0:
        raise SemEstimativa("Os meses lidos não têm receita")
    ressalvas = [f"Base: {_meses(len(receitas))} de receita e {_meses(len(compras))} de compras."]
    if any("compras" in m.detalhes.get("aproximados", []) for m in recentes):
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


@dataclass
class Analisador:
    """Estima clientes numa sessão já aberta: a do escritório ou a de um cliente só."""

    con: psycopg.Connection
    escritorio_id: UUID
    periodo: date
    prazo_da_opcao: date | None
    pelas_notas: dict[UUID, Decimal]
    numeros: dict[UUID, list[NumerosDoMes]]
    com_balancete: set[UUID]

    @classmethod
    def da_sessao(
        cls, con: psycopg.Connection, escritorio_id: UUID, hoje: date, periodo: date | None = None
    ) -> "Analisador":
        periodo = periodo or dados.inicio_da_analise(con, hoje) or hoje.replace(day=1)
        return cls(
            con, escritorio_id, periodo, dados.prazo_da_opcao(con, hoje),
            dados.parte_vendida_a_empresas(con), dados.numeros(con), dados.com_balancete(con),
        )  # fmt: skip

    def _regras(
        self, cliente: UUID, pedidas: list[tuple[str, str, date]]
    ) -> tuple[Regras, list[dict[str, str]]]:
        achadas: list[RegraDoBanco] = []
        faltam: list[str] = []
        for tributo, chave, em in pedidas:
            try:
                achadas.append(regra_vigente(self.con, self.escritorio_id, tributo, chave, em, cliente))
            except RegraNaoEncontrada:
                faltam.append(f"{tributo} {chave} em {em:%m/%Y}")
        if faltam:
            raise SemEstimativa("Falta regra revisada na tabela fiscal: " + "; ".join(faltam))
        do_motor = Regras(
            Regra(r.tributo.lower(), r.chave, r.valor, "fracao" if r.unidade == "fator" else r.unidade,
                  r.vigencia_inicio, r.vigencia_fim, r.norma, r.versao)
            for r in achadas
        )  # fmt: skip
        usadas = {
            r.versao: {"tributo": r.tributo, "chave": r.chave, "versao": r.versao, "norma": r.norma}
            for r in achadas
        }
        return do_motor, [usadas[k] for k in sorted(usadas)]

    def analisar(self, c: dados.ClienteDaCarteira) -> dict[str, Any]:
        """O resultado de um cliente. Uma falha fica nele e não derruba os outros."""
        item: dict[str, Any] = {
            "cliente_id": str(c.id), "nome": c.nome, "regime": c.regime, "compradores": c.compradores,
            "periodo": self.periodo.isoformat(), "prazo": None, "valor": None, "confianca": None,
            "projecao": None, "resultado": [], "ressalvas": [], "memoria": [], "regras": [],
        }  # fmt: skip
        try:
            with self.con.transaction():
                return item | self._estimar(c)
        except SemEstimativa as e:
            return item | {"situacao": "sem_estimativa", "motivo": str(e)}
        except Exception:
            log.exception("Falha na análise do cliente %s", c.id)
            return item | {"situacao": "sem_estimativa", "motivo": "Não foi possível calcular este cliente"}

    def _estimar(self, c: dados.ClienteDaCarteira) -> dict[str, Any]:
        if c.regime is None:
            raise SemEstimativa("Falta o regime tributário")
        base = _base(self.numeros.get(c.id, []), c.id in self.com_balancete)
        novas = [("CBS", "aliquota", self.periodo), ("IBS", "aliquota", self.periodo)]
        entrada: dict[str, Any] = {
            "fato_gerador": self.periodo.isoformat(),
            "receita_media": str(base.receita), "compras_media": str(base.compras),
        }  # fmt: skip
        ressalvas = [
            *base.ressalvas,
            "Supõe crédito sobre todas as compras, nenhuma redução de alíquota e preço e volume iguais.",
            "ICMS e ISS não entram na conta.",
            INICIO_EM_ABERTO,
        ]
        simples = c.regime == "simples"
        if simples:
            parte, origem = self._parte_empresas(c)
            if base.pis_cofins_no_das is None:
                raise SemEstimativa("Falta o extrato do PGDAS-D, que mostra o PIS e a Cofins dentro do DAS")
            entrada |= {
                "operacao": "diagnostico.simples", "parte_empresas": str(parte),
                "pis_cofins_no_das": str(base.pis_cofins_no_das),
            }  # fmt: skip
            pedidas = novas
            ressalvas += [origem, "Supõe que toda empresa compradora aproveita o crédito."]
        else:
            entrada |= {
                "operacao": "diagnostico.regime_normal", "regime": c.regime,
                "fato_gerador_atual": base.ultimo.isoformat(),
            }  # fmt: skip
            chave = f"{c.regime}.aliquota"
            pedidas = [*novas, ("PIS", chave, base.ultimo), ("COFINS", chave, base.ultimo)]
        regras, usadas = self._regras(c.id, pedidas)
        r = calcular(entrada, regras)
        saidas = {k: arredondar(v) for k, v in r.saidas.items()}
        impacto = saidas["impacto"]
        if simples:
            # Se sair não compensa, ficar no DAS não muda nada: não há valor em jogo.
            situacao = "decidir" if impacto > 0 else "sem_mudanca"
            motivo = (
                "Recolher CBS e IBS fora do DAS pode valer a pena"
                if impacto > 0
                else "Ficar no DAS é melhor nesta estimativa"
            )
            valor = impacto if impacto > 0 else Decimal("0.00")
            resultado = [
                ("Crédito das compras ao sair do DAS", saidas["credito_compras"]),
                ("Imposto a mais sobre as vendas ao sair do DAS", saidas["imposto_a_mais"]),
                ("Efeito de sair do DAS no semestre", impacto),
            ]
        else:
            situacao = "ganha" if impacto > 0 else "perde" if impacto < 0 else "sem_mudanca"
            motivo = {
                "ganha": "Paga menos com CBS e IBS do que hoje com PIS e Cofins",
                "perde": "Paga mais com CBS e IBS do que hoje com PIS e Cofins",
                "sem_mudanca": "Nada muda nesta estimativa",
            }[situacao]
            valor = impacto
            resultado = [
                ("PIS e Cofins de hoje, no semestre", saidas["atual"]),
                ("CBS e IBS, no semestre", saidas["novo"]),
                ("Diferença no semestre", impacto),
            ]
        p = calcular(
            {"operacao": "diagnostico.projecao", "fato_gerador": self.periodo.isoformat(),
             "impacto": str(valor), "receita_media": str(base.receita)},
            regras,
        )  # fmt: skip
        prazo = self.prazo_da_opcao if situacao == "decidir" else None
        return {
            "situacao": situacao, "motivo": motivo, "valor": str(valor), "confianca": base.confianca,
            "prazo": prazo.isoformat() if prazo else None,
            "receita_media": str(base.receita), "compras_media": str(base.compras),
            "projecao": {
                "mensal": str(arredondar(p.saidas["mensal"])),
                "anual": str(arredondar(p.saidas["anual"])),
                "sobre_receita": str(p.saidas["sobre_receita"].quantize(Decimal("0.0001"))),
                "reajuste": str(p.saidas["reajuste"].quantize(Decimal("0.0001"))),
            },
            "resultado": [{"rotulo": k, "valor": str(v)} for k, v in resultado],
            "ressalvas": ressalvas, "regras": usadas,
            "memoria": [{"descricao": m.descricao, "formula": m.formula, "valor": str(m.valor)}
                        for m in [*r.memoria.linhas, *p.memoria.linhas]],
        }  # fmt: skip

    def _parte_empresas(self, c: dados.ClienteDaCarteira) -> tuple[Decimal, str]:
        if c.id in self.pelas_notas:
            parte = self.pelas_notas[c.id].quantize(Decimal("0.0001"))
            return parte, f"Vendas a empresas pelas notas: {parte:.0%}."
        if c.compradores is None:
            raise SemEstimativa("Falta saber quem compra: importe as notas ou responda na página do cliente")
        parte = dados.PARTE_EMPRESAS[c.compradores]
        return parte, f"Vendas a empresas pela sua resposta: {parte:.0%}."


def _motivos(
    item: dict[str, Any], s: dados.Sinais, itens_a_corrigir: int, mais_impactado: bool, hoje: date
) -> list[dict[str, str]]:
    achados: list[tuple[str, str]] = []
    situacao = item["situacao"]
    if s.tarefas_atrasadas:
        achados.append(("atencao", f"Tarefas atrasadas: {s.tarefas_atrasadas}"))
    if item["prazo"] and date.fromisoformat(item["prazo"]) - hoje <= PRAZO_PROXIMO:
        prazo = date.fromisoformat(item["prazo"])
        achados.append(("atencao", f"A opção do Simples termina em {prazo:%d/%m/%Y}"))
    if s.pareceres_a_revisar:
        achados.append(("atencao", "Há relatório aprovado que venceu ou usa regra que mudou"))
    if mais_impactado:
        achados.append(("impacto", f"{item['motivo']}: {brl(item['valor'])} no semestre"))
    if situacao == "perde":
        reajuste = pct(item["projecao"]["reajuste"])
        achados.append(("preco", f"Um reajuste de {reajuste} no preço anularia a perda estimada"))
    if situacao == "decidir":
        achados.append(("regime", "Avaliar recolher CBS e IBS fora do DAS"))
    if itens_a_corrigir:
        achados.append(("revisao", f"Itens de nota com classificação a corrigir: {itens_a_corrigir}"))
    if s.notas_com_divergencia:
        achados.append(("revisao", f"Notas com total que não confere: {s.notas_com_divergencia}"))
    if s.numeros_mais_novos:
        achados.append(("revisao", "Há números mais novos que o último relatório aprovado"))
    if situacao == "sem_estimativa":
        achados.append(("dados", item["motivo"]))
    return [{"tipo": t, "texto": x} for t, x in achados]


def analisar_carteira(con: psycopg.Connection, escritorio_id: UUID, hoje: date) -> dict[str, Any]:
    with abrir_sessao(con, escritorio_id):
        analisador = Analisador.da_sessao(con, escritorio_id, hoje)
        itens = [analisador.analisar(c) for c in dados.clientes(con)]
        sinais = dados.sinais(con, hoje)
        a_corrigir = classificacao.itens_com_problema(con)
    com_valor = [i for i in itens if i["valor"] and Decimal(i["valor"]) != 0]
    com_valor.sort(key=lambda i: -abs(Decimal(i["valor"])))
    mais = {i["cliente_id"] for i in com_valor[:MAIS_IMPACTADOS]}
    for i in itens:
        cid = UUID(i["cliente_id"])
        i["motivos"] = _motivos(i, sinais[cid], a_corrigir.get(cid, 0), i["cliente_id"] in mais, hoje)

    def ordem(i: dict[str, Any]) -> tuple[bool, Decimal, bool, str]:
        urgente = any(m["tipo"] == "atencao" for m in i["motivos"])
        return not urgente, -abs(Decimal(i["valor"] or 0)), i["valor"] is None, i["nome"].lower()

    itens.sort(key=ordem)
    prazo = analisador.prazo_da_opcao
    return {
        "periodo": analisador.periodo.isoformat(),
        "prazo_da_opcao": prazo.isoformat() if prazo else None,
        "clientes": itens,
        "totais": {t: sum(any(m["tipo"] == t for m in i["motivos"]) for i in itens) for t in MOTIVOS},
    }


def analisar_cliente(
    con: psycopg.Connection,
    escritorio_id: UUID,
    cliente_id: UUID,
    hoje: date,
    *,
    periodo: date | None = None,
    regime: str | None = None,
) -> dict[str, Any]:
    """A análise de um cliente, com os motivos dele. `regime` vale quando o cadastro não tem."""
    with abrir_sessao(con, escritorio_id, cliente_id):
        analisador = Analisador.da_sessao(con, escritorio_id, hoje, periodo)
        (c,) = dados.clientes(con)
        if c.regime is None and regime:
            c = dados.ClienteDaCarteira(c.id, c.nome, regime, c.compradores)
        item = analisador.analisar(c)
        a_corrigir = classificacao.itens_com_problema(con).get(cliente_id, 0)
        impactado = bool(item["valor"] and Decimal(item["valor"]) != 0)
        item["motivos"] = _motivos(item, dados.sinais(con, hoje)[cliente_id], a_corrigir, impactado, hoje)
    return item
