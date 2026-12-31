"""Importação de clientes do Domínio: empresas, balancetes, conferência e entrada na carteira.

A leitura dos arquivos é do pacote `leitores`; aqui entra só o que já foi lido. Todo o andamento
fica no banco. Desfazer tira da carteira quem entrou, mas nunca apaga documento original.
"""

import hashlib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from banco import cnpj as cnpj_mod
from banco.armazenamento import Armazenamento
from banco.autenticacao import Acao, Usuario, exigir
from banco.clientes import REGIMES, criar_cliente
from banco.documentos import enviar_documento
from banco.sessao import abrir_sessao

RESPOSTAS = ("venda", "outra_receita")
CAMPOS = ("receita", "compras", "folha")


class ImportacaoInvalida(ValueError):
    """O pedido não pode ser feito. A mensagem é para o usuário."""


class ImportacaoNaoEncontrada(Exception):
    pass


@dataclass(frozen=True)
class EmpresaParaImportar:
    cnpj: str
    nome: str
    regime: str | None = None
    situacao: str = ""
    ativa: bool = True


@dataclass(frozen=True)
class ArquivoParaImportar:
    nome: str
    tipo: str  # balancete | pgdas | faturamento
    conteudo: bytes
    empresa: str
    cnpj: str | None
    competencia: date
    dados: dict[str, Any]
    regime: str | None = None


@dataclass(frozen=True)
class Duvida:
    codigo: str
    nome: str
    valor: Decimal
    resposta: str | None


@dataclass(frozen=True)
class Mes:
    competencia: date
    receita: Decimal | None
    compras: Decimal | None
    folha: Decimal | None
    fecha: bool | None  # None quando não há balancete neste mês
    aproximados: list[str]
    origens: dict[str, str]
    avisos: list[str]
    duvidas: list[Duvida]
    das: dict[str, Any] | None = None  # do PGDAS-D: receita declarada e débitos por tributo


@dataclass(frozen=True)
class Empresa:
    id: UUID
    cnpj: str
    nome: str
    regime: str | None
    situacao: str
    origem: str
    escolhida: bool
    ja_na_carteira: bool
    cliente_id: UUID | None
    entrou_agora: bool
    meses: list[Mes] = field(default_factory=list)

    @property
    def tem_balancete(self) -> bool:
        return any(m.fecha is not None for m in self.meses)


@dataclass(frozen=True)
class Arquivo:
    id: UUID
    empresa_id: UUID | None
    nome: str
    tipo: str
    competencia: date
    empresa_no_arquivo: str
    dados: dict[str, Any]


@dataclass(frozen=True)
class Importacao:
    id: UUID
    estado: str
    criado_em: datetime
    adicionada_em: datetime | None
    empresas: list[Empresa]
    arquivos: list[Arquivo]

    @property
    def escolhidas(self) -> list[Empresa]:
        return [e for e in self.empresas if e.escolhida]

    @property
    def pendencias(self) -> list[str]:
        """O que falta antes de entrar na carteira."""
        faltam = []
        if not self.escolhidas:
            faltam.append("Escolha ao menos uma empresa na etapa 1.")
        faltam += [
            f"Diga de qual empresa é o arquivo {a.nome}."
            for a in self.arquivos
            if a.empresa_id is None
        ]
        for e in self.escolhidas:
            abertas = {(d.codigo, d.nome) for m in e.meses for d in m.duvidas if d.resposta is None}
            if abertas:
                plural = "conta" if len(abertas) == 1 else "contas"
                faltam.append(f"Responda sobre {len(abertas)} {plural} de {e.nome} na etapa 3.")
        return faltam


# Leitura


def importacao_aberta(con: psycopg.Connection, usuario: Usuario) -> Importacao | None:
    return _primeira(con, usuario, "estado = 'aberta'", "criado_em")


def ultima_adicionada(con: psycopg.Connection, usuario: Usuario) -> Importacao | None:
    return _primeira(con, usuario, "estado = 'adicionada'", "adicionada_em")


def _primeira(
    con: psycopg.Connection, usuario: Usuario, onde: str, ordem: str
) -> Importacao | None:
    with abrir_sessao(con, usuario.escritorio_id):
        linha = con.execute(
            f"SELECT id FROM importacao WHERE {onde} ORDER BY {ordem} DESC LIMIT 1"  # noqa: S608
        ).fetchone()
    return obter_importacao(con, usuario, linha[0]) if linha else None


def obter_importacao(con: psycopg.Connection, usuario: Usuario, importacao_id: UUID) -> Importacao:
    exigir(usuario, Acao.USAR)
    with abrir_sessao(con, usuario.escritorio_id):
        cabeca = con.execute(
            "SELECT id, estado, criado_em, adicionada_em FROM importacao WHERE id = %s",
            (importacao_id,),
        ).fetchone()
        if cabeca is None:
            raise ImportacaoNaoEncontrada(str(importacao_id))
        arquivos = [
            Arquivo(*a)
            for a in con.execute(
                "SELECT id, empresa_id, nome, tipo, competencia, empresa_no_arquivo, dados"
                " FROM importacao_arquivo WHERE importacao_id = %s ORDER BY competencia, nome",
                (importacao_id,),
            )
        ]
        respostas = {
            (r[0], r[1], r[2]): r[3]
            for r in con.execute(
                "SELECT cnpj, codigo, nome, resposta FROM conta_resposta WHERE cnpj IN"
                " (SELECT cnpj FROM importacao_empresa WHERE importacao_id = %s)",
                (importacao_id,),
            )
        }
        linhas = con.execute(
            "SELECT e.id, e.cnpj, e.nome, e.regime, e.situacao, e.origem, e.escolhida,"
            " EXISTS (SELECT 1 FROM cliente c WHERE c.cnpj = e.cnpj AND c.arquivado_em IS NULL)"
            "   AND NOT e.entrou_agora,"
            " e.cliente_id, e.entrou_agora"
            " FROM importacao_empresa e WHERE e.importacao_id = %s ORDER BY lower(e.nome), e.cnpj",
            (importacao_id,),
        ).fetchall()
    empresas = []
    for e in linhas:
        da_empresa = [a for a in arquivos if a.empresa_id == e[0]]
        empresas.append(replace(Empresa(*e), meses=_meses(da_empresa, e[1], respostas)))
    return Importacao(cabeca[0], cabeca[1], cabeca[2], cabeca[3], empresas, arquivos)


def _meses(
    arquivos: Sequence[Arquivo], cnpj: str, respostas: dict[tuple[str, str, str], str]
) -> list[Mes]:
    # Um relatório de faturamento cobre vários meses; se dois cobrem o mesmo, vale o mais novo.
    faturado: dict[date, dict[str, Any]] = {}
    for a in sorted(arquivos, key=lambda a: a.competencia):
        if a.tipo == "faturamento":
            faturado |= {date.fromisoformat(m): v for m, v in a.dados["receitas"].items()}
    saida = []
    for competencia in sorted({a.competencia for a in arquivos} | faturado.keys()):
        do_mes = {a.tipo: a.dados for a in arquivos if a.competencia == competencia}
        mes = _mes(competencia, do_mes.get("balancete"), do_mes.get("pgdas"), cnpj, respostas)
        mes = _com_faturamento(mes, faturado.get(competencia))
        avisos = do_mes.get("faturamento", {}).get("avisos", [])
        saida.append(replace(mes, avisos=[*mes.avisos, *avisos]))
    return saida


def _com_faturamento(mes: Mes, faturado: dict[str, Any] | None) -> Mes:
    """O faturamento completa a receita dos meses sem balancete nem PGDAS-D e confere os outros."""
    if faturado is None:
        return mes
    valor = Decimal(faturado["valor"])
    if mes.receita is None:
        return replace(mes, receita=valor, origens={**mes.origens, "receita": faturado["origem"]})
    if mes.receita == valor:
        return mes
    diferenca = _brl(mes.receita - valor)
    aviso = f"A receita difere da do relatório de faturamento (diferença de R$ {diferenca})."
    return replace(mes, avisos=[*mes.avisos, aviso])


def _mes(
    competencia: date,
    balancete: dict[str, Any] | None,
    pgdas: dict[str, Any] | None,
    cnpj: str,
    respostas: dict[tuple[str, str, str], str],
) -> Mes:
    valores: dict[str, Decimal | None] = dict.fromkeys(CAMPOS)
    origens: dict[str, str] = {}
    aproximados: list[str] = []
    avisos: list[str] = []
    duvidas: list[Duvida] = []
    if balancete:
        for campo in CAMPOS:
            lido = balancete.get(campo)
            if lido:
                valores[campo] = Decimal(lido["valor"])
                origens[campo] = lido["origem"]
                if lido["aproximado"]:
                    aproximados.append(campo)
        avisos += balancete["avisos"]
        duvidas = [
            Duvida(
                d["codigo"],
                d["nome"],
                Decimal(d["valor"]),
                respostas.get((cnpj, d["codigo"], d["nome"])),
            )
            for d in balancete["duvidas"]
        ]
        vendas = [d for d in duvidas if d.resposta == "venda"]
        if vendas and valores["receita"] is not None:
            valores["receita"] += sum((d.valor for d in vendas), Decimal(0))
            origens["receita"] += "; mais " + ", ".join(
                f"conta {d.codigo} {d.nome}" for d in vendas
            )
    if pgdas:
        avisos += pgdas["avisos"]
        declarada = Decimal(pgdas["receita"]["valor"])
        if valores["receita"] is None:
            valores["receita"], origens["receita"] = declarada, pgdas["receita"]["origem"]
        elif valores["receita"] != declarada:
            avisos.append(
                f"A receita do balancete difere da declarada no PGDAS-D"
                f" (diferença de R$ {_brl(valores['receita'] - declarada)})."
            )
        if pgdas.get("folha"):  # a folha declarada vale mais que a estimada pelo balancete
            valores["folha"], origens["folha"] = (
                Decimal(pgdas["folha"]["valor"]),
                pgdas["folha"]["origem"],
            )
            aproximados = [c for c in aproximados if c != "folha"]
    return Mes(
        competencia=competencia,
        receita=valores["receita"],
        compras=valores["compras"],
        folha=valores["folha"],
        fecha=balancete["fecha"] if balancete else None,
        aproximados=aproximados,
        origens=origens,
        avisos=avisos,
        duvidas=duvidas,
        das={"receita": pgdas["receita"]["valor"], "debitos": pgdas.get("debitos", {})}
        if pgdas
        else None,
    )


def _brl(valor: Decimal) -> str:
    return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


# Mudanças


@contextmanager
def _aberta(con: psycopg.Connection, usuario: Usuario, importacao_id: UUID) -> Iterator[None]:
    """Transação com a importação travada; só muda o que ainda não entrou na carteira."""
    exigir(usuario, Acao.USAR)
    with abrir_sessao(con, usuario.escritorio_id):
        if _travar(con, importacao_id)[0] != "aberta":
            raise ImportacaoInvalida("Esta importação já foi encerrada")
        yield


def _travar(con: psycopg.Connection, importacao_id: UUID) -> tuple[str, datetime | None]:
    linha = con.execute(
        "SELECT estado, adicionada_em FROM importacao WHERE id = %s FOR UPDATE", (importacao_id,)
    ).fetchone()
    if linha is None:
        raise ImportacaoNaoEncontrada(str(importacao_id))
    return linha[0], linha[1]


def abrir_importacao(con: psycopg.Connection, usuario: Usuario) -> UUID:
    """Começa uma importação ou devolve a que já está aberta."""
    exigir(usuario, Acao.USAR)
    with abrir_sessao(con, usuario.escritorio_id):
        con.execute(
            "INSERT INTO importacao (escritorio_id, criado_por) VALUES (%s, %s)"
            " ON CONFLICT (escritorio_id) WHERE estado = 'aberta' DO NOTHING",
            (usuario.escritorio_id, usuario.id),
        )
        linha = con.execute("SELECT id FROM importacao WHERE estado = 'aberta'").fetchone()
    assert linha is not None
    resultado: UUID = linha[0]
    return resultado


def descartar(con: psycopg.Connection, usuario: Usuario, importacao_id: UUID) -> None:
    with _aberta(con, usuario, importacao_id):
        con.execute("UPDATE importacao SET estado = 'descartada' WHERE id = %s", (importacao_id,))


def incluir_empresas(
    con: psycopg.Connection,
    usuario: Usuario,
    importacao_id: UUID,
    empresas: Sequence[EmpresaParaImportar],
) -> list[str]:
    """Põe na importação as empresas da relação. Devolve o que não entrou e por quê."""
    avisos = []
    with _aberta(con, usuario, importacao_id):
        for e in empresas:
            try:
                _incluir_empresa(con, usuario, importacao_id, e, "relacao")
            except cnpj_mod.CnpjInvalido as erro:
                avisos.append(f"{e.nome}: {erro}.")
    return avisos


def _incluir_empresa(
    con: psycopg.Connection,
    usuario: Usuario,
    importacao_id: UUID,
    e: EmpresaParaImportar,
    origem: str,
) -> UUID:
    """Uma linha por CNPJ. Reenviar completa o que faltava, sem mexer na escolha da pessoa."""
    cnpj = cnpj_mod.validar(e.cnpj)
    ja_existe = con.execute(
        "SELECT nome, regime FROM cliente WHERE cnpj = %s AND arquivado_em IS NULL", (cnpj,)
    ).fetchone()
    nome, regime = ja_existe if ja_existe else (" ".join(e.nome.split())[:200], e.regime)
    # Da relação, só entra marcada a empresa nova e ativa; quem mandou arquivo quer a empresa.
    escolhida = origem != "relacao" or (ja_existe is None and e.ativa)
    linha = con.execute(
        "INSERT INTO importacao_empresa (importacao_id, escritorio_id, cnpj, nome, regime,"
        " situacao, origem, escolhida) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (importacao_id, cnpj) DO UPDATE SET"
        # O relatório de faturamento corta nomes longos: fica o mais completo.
        " nome = CASE WHEN starts_with(excluded.nome, importacao_empresa.nome)"
        "   THEN excluded.nome ELSE importacao_empresa.nome END,"
        " regime = coalesce(importacao_empresa.regime, excluded.regime),"
        " situacao = coalesce(nullif(excluded.situacao, ''), importacao_empresa.situacao)"
        " RETURNING id",
        (importacao_id, usuario.escritorio_id, cnpj, nome, regime, e.situacao, origem, escolhida),
    ).fetchone()
    assert linha is not None
    resultado: UUID = linha[0]
    return resultado


def incluir_arquivo(
    con: psycopg.Connection,
    armazenamento: Armazenamento,
    usuario: Usuario,
    importacao_id: UUID,
    arquivo: ArquivoParaImportar,
) -> None:
    """Guarda um balancete ou extrato já lido e liga à empresa pelo CNPJ."""
    hash_ = hashlib.sha256(arquivo.conteudo).hexdigest()
    caminho = f"{usuario.escritorio_id}/importacoes/{importacao_id}/{hash_}"
    with _aberta(con, usuario, importacao_id):
        if con.execute(
            "SELECT 1 FROM importacao_arquivo WHERE importacao_id = %s AND hash_sha256 = %s",
            (importacao_id, hash_),
        ).fetchone():
            raise ImportacaoInvalida("Este arquivo já foi enviado")
        empresa_id = None
        if arquivo.cnpj is not None:
            try:
                empresa_id = _incluir_empresa(
                    con, usuario, importacao_id,
                    EmpresaParaImportar(arquivo.cnpj, arquivo.empresa, arquivo.regime),
                    arquivo.tipo,
                )  # fmt: skip
            except cnpj_mod.CnpjInvalido:
                empresa_id = None  # CNPJ ilegível: a pessoa diz de quem é
        if empresa_id is not None:
            _conferir_vaga(con, empresa_id, arquivo.tipo, arquivo.competencia)
            _escolher_se_ja_e_cliente(con, empresa_id)
        if not armazenamento.existe(caminho):
            armazenamento.gravar(caminho, arquivo.conteudo)
        con.execute(
            "INSERT INTO importacao_arquivo (importacao_id, escritorio_id, empresa_id, nome, tipo,"
            " competencia, empresa_no_arquivo, hash_sha256, caminho, dados)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (importacao_id, usuario.escritorio_id, empresa_id, arquivo.nome[:200], arquivo.tipo,
             arquivo.competencia, arquivo.empresa, hash_, caminho, Jsonb(arquivo.dados)),
        )  # fmt: skip


def _escolher_se_ja_e_cliente(con: psycopg.Connection, empresa_id: UUID) -> None:
    """Cliente que já está na carteira não vem marcado da relação; com arquivo novo, entra."""
    con.execute(
        "UPDATE importacao_empresa e SET escolhida = true WHERE e.id = %s AND EXISTS"
        " (SELECT 1 FROM cliente c WHERE c.cnpj = e.cnpj AND c.arquivado_em IS NULL)",
        (empresa_id,),
    )


def _conferir_vaga(con: psycopg.Connection, empresa_id: UUID, tipo: str, competencia: date) -> None:
    outro = con.execute(
        "SELECT nome FROM importacao_arquivo"
        " WHERE empresa_id = %s AND tipo = %s AND competencia = %s",
        (empresa_id, tipo, competencia),
    ).fetchone()
    if outro:
        raise ImportacaoInvalida(
            f"Já há um arquivo de {competencia:%m/%Y} desta empresa ({outro[0]}). Remova-o antes"
        )


def ligar_arquivo(
    con: psycopg.Connection, usuario: Usuario, importacao_id: UUID, arquivo_id: UUID, cnpj: str
) -> None:
    """A pessoa diz de qual empresa é um arquivo que não trouxe o CNPJ."""
    with _aberta(con, usuario, importacao_id):
        arquivo = con.execute(
            "SELECT tipo, competencia, empresa_id FROM importacao_arquivo"
            " WHERE id = %s AND importacao_id = %s",
            (arquivo_id, importacao_id),
        ).fetchone()
        if arquivo is None:
            raise ImportacaoInvalida("Arquivo não encontrado nesta importação")
        if arquivo[2] is not None:
            raise ImportacaoInvalida("Este arquivo já está ligado a uma empresa")
        try:
            normalizado = cnpj_mod.validar(cnpj)
        except cnpj_mod.CnpjInvalido as erro:
            raise ImportacaoInvalida(str(erro)) from erro
        empresa = con.execute(
            "SELECT id FROM importacao_empresa WHERE importacao_id = %s AND cnpj = %s",
            (importacao_id, normalizado),
        ).fetchone()
        if empresa is None:
            cliente = con.execute(
                "SELECT nome FROM cliente WHERE cnpj = %s AND arquivado_em IS NULL", (normalizado,)
            ).fetchone()
            if cliente is None:
                raise ImportacaoInvalida("Escolha uma empresa da lista ou um cliente da carteira")
            nova = EmpresaParaImportar(normalizado, cliente[0])
            empresa = (_incluir_empresa(con, usuario, importacao_id, nova, "carteira"),)
        _conferir_vaga(con, empresa[0], arquivo[0], arquivo[1])
        _escolher_se_ja_e_cliente(con, empresa[0])
        con.execute(
            "UPDATE importacao_arquivo SET empresa_id = %s WHERE id = %s", (empresa[0], arquivo_id)
        )


def remover_arquivo(
    con: psycopg.Connection, usuario: Usuario, importacao_id: UUID, arquivo_id: UUID
) -> None:
    with _aberta(con, usuario, importacao_id):
        con.execute(
            "DELETE FROM importacao_arquivo WHERE id = %s AND importacao_id = %s",
            (arquivo_id, importacao_id),
        )


def mudar_empresa(
    con: psycopg.Connection,
    usuario: Usuario,
    importacao_id: UUID,
    empresa_id: UUID,
    *,
    escolhida: bool | None = None,
    regime: str | None = None,
) -> None:
    if regime is not None and regime not in REGIMES:
        raise ImportacaoInvalida("Regime inválido")
    with _aberta(con, usuario, importacao_id):
        mudou = con.execute(
            "UPDATE importacao_empresa SET escolhida = coalesce(%s, escolhida),"
            " regime = coalesce(%s, regime) WHERE id = %s AND importacao_id = %s",
            (escolhida, regime, empresa_id, importacao_id),
        ).rowcount
        if not mudou:
            raise ImportacaoInvalida("Empresa não encontrada nesta importação")


def responder_conta(  # noqa: PLR0913
    con: psycopg.Connection,
    usuario: Usuario,
    importacao_id: UUID,
    empresa_id: UUID,
    codigo: str,
    nome: str,
    resposta: str,
) -> None:
    """Guarda o que é a conta. A resposta vale para todos os meses desta empresa."""
    if resposta not in RESPOSTAS:
        raise ImportacaoInvalida("Resposta inválida")
    with _aberta(con, usuario, importacao_id):
        empresa = next(
            (
                e
                for e in obter_importacao(con, usuario, importacao_id).empresas
                if e.id == empresa_id
            ),
            None,
        )
        perguntadas = (
            {(d.codigo, d.nome) for m in empresa.meses for d in m.duvidas} if empresa else set()
        )
        if empresa is None or (codigo, nome) not in perguntadas:
            raise ImportacaoInvalida("Esta conta não está em dúvida nesta importação")
        con.execute(
            "INSERT INTO conta_resposta (escritorio_id, cnpj, codigo, nome, resposta,"
            " respondida_por) VALUES (%s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (escritorio_id, cnpj, codigo, nome)"
            " DO UPDATE SET resposta = excluded.resposta, respondida_por = excluded.respondida_por,"
            " respondida_em = now()",
            (usuario.escritorio_id, empresa.cnpj, codigo, nome, resposta, usuario.id),
        )


# Entrada na carteira


def adicionar(
    con: psycopg.Connection, armazenamento: Armazenamento, usuario: Usuario, importacao_id: UUID
) -> None:
    """Cria os clientes escolhidos, guarda os arquivos na pasta de cada um e os números do mês.

    Tudo ou nada: se um passo falha, ninguém entra.
    """
    with _aberta(con, usuario, importacao_id):
        importacao = obter_importacao(con, usuario, importacao_id)
        if importacao.pendencias:
            raise ImportacaoInvalida(importacao.pendencias[0])
        for e in importacao.escolhidas:
            existente = con.execute(
                "SELECT id FROM cliente WHERE cnpj = %s AND arquivado_em IS NULL", (e.cnpj,)
            ).fetchone()
            cliente_id: UUID = (
                existente[0]
                if existente
                else criar_cliente(con, usuario, nome=e.nome, cnpj=e.cnpj, regime=e.regime)
            )
            con.execute(
                "UPDATE importacao_empresa SET cliente_id = %s, entrou_agora = %s WHERE id = %s",
                (cliente_id, existente is None, e.id),
            )
            _guardar_arquivos(con, armazenamento, usuario, e.id, cliente_id)
            _guardar_meses(con, usuario, importacao_id, cliente_id, e.meses)
        con.execute(
            "UPDATE importacao SET estado = 'adicionada', adicionada_em = now(),"
            " adicionada_por = %s WHERE id = %s",
            (usuario.id, importacao_id),
        )


def _guardar_arquivos(
    con: psycopg.Connection,
    armazenamento: Armazenamento,
    usuario: Usuario,
    empresa_id: UUID,
    cliente_id: UUID,
) -> None:
    for nome, tipo, competencia, caminho in con.execute(
        "SELECT nome, tipo, competencia, caminho FROM importacao_arquivo WHERE empresa_id = %s",
        (empresa_id,),
    ).fetchall():
        enviar_documento(
            con, armazenamento, usuario, cliente_id=cliente_id, competencia=competencia,
            nome=nome, tipo=tipo, conteudo=armazenamento.ler(caminho),
        )  # fmt: skip


def _guardar_meses(
    con: psycopg.Connection,
    usuario: Usuario,
    importacao_id: UUID | None,
    cliente_id: UUID,
    meses: Sequence[Mes],
) -> None:
    for m in meses:
        detalhes = {
            "origens": m.origens,
            "aproximados": m.aproximados,
            "avisos": m.avisos,
            "fecha": m.fecha,
            "das": m.das,
        }
        con.execute(
            "INSERT INTO cliente_mes (escritorio_id, cliente_id, competencia, importacao_id,"
            " receita, compras, folha, detalhes) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (usuario.escritorio_id, cliente_id, m.competencia, importacao_id, m.receita, m.compras,
             m.folha, Jsonb(detalhes)),
        )  # fmt: skip


# O que prova que alguém já trabalhou no cliente depois da entrada: tabela e coluna de quando.
# Tarefa que o app abriu sozinho não conta.
_TRABALHO = (("documento", "criado_em"), ("nota_fiscal", "importado_em"),
             ("orientacao", "criado_em"),
             ("(SELECT * FROM tarefa WHERE chave IS NULL OR chave LIKE 'checklist:%%')",
              "criado_em"),
             ("workflow_andamento", "criado_em"), ("artefato", "criado_em"),
             ("execucao", "criado_em"), ("regra", "criado_em"),
             ("cliente_mes", "criado_em"))  # fmt: skip


def desfazer(con: psycopg.Connection, usuario: Usuario, importacao_id: UUID) -> None:
    """Tira da carteira quem entrou nesta importação e volta a etapa para correção.

    Quem já era cliente continua; só perde os números que vieram daqui. Os arquivos originais ficam
    guardados. Se alguém já trabalhou em um dos clientes, nada é desfeito.
    """
    exigir(usuario, Acao.USAR)
    with abrir_sessao(con, usuario.escritorio_id):
        estado, adicionada_em = _travar(con, importacao_id)
        if estado != "adicionada":
            raise ImportacaoInvalida("Não há entrada na carteira para desfazer")
        if con.execute("SELECT 1 FROM importacao WHERE estado = 'aberta'").fetchone():
            raise ImportacaoInvalida(
                "Há outra importação em andamento. Termine ou descarte antes de desfazer"
            )
        condicoes = " OR ".join(
            f"EXISTS (SELECT 1 FROM {t} x WHERE x.cliente_id = e.cliente_id AND x.{q} > %(em)s)"
            for t, q in _TRABALHO
        )
        usados = con.execute(
            "SELECT e.nome FROM importacao_empresa e"  # noqa: S608
            f" WHERE e.importacao_id = %(id)s AND e.entrou_agora AND ({condicoes}) ORDER BY e.nome",
            {"em": adicionada_em, "id": importacao_id},
        ).fetchall()
        if usados:
            nomes = ", ".join(u[0] for u in usados)
            raise ImportacaoInvalida(f"Não dá para desfazer: já há trabalho novo em {nomes}")
        con.execute("DELETE FROM cliente_mes WHERE importacao_id = %s", (importacao_id,))
        con.execute(
            "UPDATE cliente SET arquivado_em = now() WHERE id IN (SELECT cliente_id"
            " FROM importacao_empresa WHERE importacao_id = %s AND entrou_agora)",
            (importacao_id,),
        )
        con.execute(
            "UPDATE importacao_empresa SET cliente_id = NULL, entrou_agora = false"
            " WHERE importacao_id = %s",
            (importacao_id,),
        )
        con.execute(
            "UPDATE importacao SET estado = 'aberta', adicionada_em = NULL, adicionada_por = NULL"
            " WHERE id = %s",
            (importacao_id,),
        )


# Arquivo enviado na página do cliente


def ler_na_pagina_do_cliente(
    con: psycopg.Connection,
    usuario: Usuario,
    cliente_id: UUID,
    documento_id: UUID,
    arquivo: ArquivoParaImportar,
) -> None:
    """Guarda o que foi lido de um arquivo enviado na página do cliente e refaz os números dele.

    Junta com o que veio das importações; para o mesmo tipo e mês, vale o arquivo mais novo.
    """
    exigir(usuario, Acao.USAR)
    with abrir_sessao(con, usuario.escritorio_id):
        cliente = con.execute("SELECT cnpj FROM cliente WHERE id = %s", (cliente_id,)).fetchone()
        if cliente is None:
            raise ImportacaoInvalida("Cliente não encontrado")
        if arquivo.cnpj is None or cnpj_mod.normalizar(arquivo.cnpj) != cliente[0]:
            raise ImportacaoInvalida("O CNPJ do arquivo não é o deste cliente")
        con.execute(
            "INSERT INTO cliente_leitura (documento_id, escritorio_id, cliente_id, nome, tipo,"
            " competencia, dados) VALUES (%s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (documento_id) DO NOTHING",
            (documento_id, usuario.escritorio_id, cliente_id, arquivo.nome[:200], arquivo.tipo,
             arquivo.competencia, Jsonb(arquivo.dados)),
        )  # fmt: skip
        lidos = [
            Arquivo(linha[0], None, *linha[1:])
            for linha in con.execute(
                "SELECT id, nome, tipo, competencia, '', dados FROM ("
                " SELECT a.id, a.nome, a.tipo, a.competencia, a.dados, i.adicionada_em AS em"
                "  FROM importacao_arquivo a JOIN importacao_empresa e ON e.id = a.empresa_id"
                "  JOIN importacao i ON i.id = a.importacao_id"
                "  WHERE e.cliente_id = %(c)s AND i.estado = 'adicionada'"
                " UNION ALL SELECT documento_id, nome, tipo, competencia, dados, criado_em"
                "  FROM cliente_leitura WHERE cliente_id = %(c)s) x ORDER BY em",
                {"c": cliente_id},
            )
        ]
        respostas = {
            (cliente[0], r[0], r[1]): r[2]
            for r in con.execute(
                "SELECT codigo, nome, resposta FROM conta_resposta WHERE cnpj = %s", (cliente[0],)
            )
        }
        validos = {(a.tipo, a.competencia): a for a in lidos}
        con.execute(
            "DELETE FROM cliente_mes WHERE cliente_id = %s AND importacao_id IS NULL",
            (cliente_id,),
        )
        meses = _meses(list(validos.values()), cliente[0], respostas)
        _guardar_meses(con, usuario, None, cliente_id, [_com_duvidas(m) for m in meses])


def _com_duvidas(mes: Mes) -> Mes:
    """Aqui ninguém responde sobre a conta duvidosa: ela fica fora da receita, com aviso."""
    abertas = ", ".join(f"{d.codigo} {d.nome}" for d in mes.duvidas if d.resposta is None)
    if not abertas:
        return mes
    aviso = f"Contas fora da receita, por dúvida se são venda: {abertas}."
    return replace(mes, avisos=[*mes.avisos, aviso])


@dataclass(frozen=True)
class NumerosDoMes:
    competencia: date
    receita: Decimal | None
    compras: Decimal | None
    folha: Decimal | None
    detalhes: dict[str, Any]


def numeros_do_cliente(
    con: psycopg.Connection, usuario: Usuario, cliente_id: UUID
) -> list[NumerosDoMes]:
    """Receita, compras e folha por mês; se um mês foi importado de novo, vale o mais recente."""
    with abrir_sessao(con, usuario.escritorio_id, cliente_id):
        linhas = con.execute(
            "SELECT DISTINCT ON (competencia) competencia, receita, compras, folha, detalhes"
            " FROM cliente_mes ORDER BY competencia, criado_em DESC, importacao_id NULLS FIRST"
        ).fetchall()
    return [NumerosDoMes(*linha) for linha in linhas]
