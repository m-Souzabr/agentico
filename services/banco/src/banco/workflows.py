"""Workflows da reforma: cinco fluxos de quatro etapas, a última é a aprovação do contador.

Todo o andamento fica no banco. Uma etapa do agente é uma tarefa com prazo de reserva: se o servidor
reinicia no meio, a reserva vence e a etapa é retomada, sem perder o que já estava salvo.
O que cada workflow faz de verdade (cálculo, comparação etc.) entra por `registrar_etapa`; a
primeira etapa de todos, que junta os dados e pergunta só o que não achou, já vem pronta.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from banco.autenticacao import Acao, Usuario, exigir, pode
from banco.sessao import abrir_sessao

log = logging.getLogger(__name__)

RESERVA = timedelta(minutes=5)
COMPRADORES = ("empresas", "consumidores", "meio_a_meio", "nao_sei")
REGIMES = {"simples": "Simples Nacional", "presumido": "Lucro Presumido", "real": "Lucro Real"}


class WorkflowInvalido(ValueError):
    """O pedido não faz sentido (dado errado ou faltando). A mensagem é para o usuário."""


class EstadoIncompativel(Exception):
    """O pedido é válido, mas não neste momento do andamento. A mensagem é para o usuário."""


class WorkflowNaoEncontrado(Exception):
    pass


class NaoAprovado(Exception):
    """Algo foi exportado ou enviado sem a aprovação vigente do contador."""


@dataclass(frozen=True)
class Etapa:
    numero: int
    titulo: str
    quem: Literal["agente", "contador"]
    aprovacao: bool = False
    entra_com: str = ""  # tarefa que entrega o trabalho desta etapa, enquanto não existir


@dataclass(frozen=True)
class Entrada:
    """Dado de que o workflow precisa: o agente procura nos arquivos e só pergunta o que falta."""

    chave: str
    rotulo: str
    origem: str  # cliente.regime | documento:<tipo> | notas | parecer_aprovado | pergunta
    formato: Literal["texto", "regime", "mes", "data", "comprador"] = "texto"
    se_faltar: str = ""  # o que o contador faz quando o dado não está nos arquivos


@dataclass(frozen=True)
class Definicao:
    id: str
    titulo: str
    descricao: str
    por_cliente: bool
    etapas: tuple[Etapa, ...]
    entradas: tuple[Entrada, ...] = ()
    recalcula_ao_responder: bool = False  # resposta nova pede refazer a etapa 3


def _quatro_etapas(
    reunir: str, analisar: str, conferir: str, aprovar: str, entra_com: str
) -> tuple[Etapa, ...]:
    return (
        Etapa(1, reunir, "agente"),
        Etapa(2, analisar, "agente", entra_com=entra_com),
        Etapa(3, conferir, "contador"),
        Etapa(4, aprovar, "contador", aprovacao=True),
    )


CATALOGO: dict[str, Definicao] = {
    d.id: d
    for d in (
        Definicao(
            "diagnostico",
            "Diagnóstico da carteira",
            "Clientes ordenados por impacto e prazo.",
            False,
            (
                Etapa(1, "Clientes", "agente"),
                Etapa(2, "Completar", "contador"),
                Etapa(3, "Impacto", "agente", entra_com="#36"),
                Etapa(4, "Prioridades", "contador", aprovacao=True),
            ),
            (Entrada("periodo", "Primeiro mês do semestre analisado", "pergunta", "mes"),),
            recalcula_ao_responder=True,
        ),
        Definicao(
            "simulacao",
            "Simulação do cliente",
            "Comparação em reais entre os regimes e o parecer.",
            True,
            _quatro_etapas(
                "Reunir os arquivos do cliente",
                "Simular o regime atual e o regular",
                "Conferir as premissas e o resultado",
                "Aprovar o parecer",
                "#35",
            ),
            (
                Entrada("regime", "Regime tributário do cliente", "cliente.regime", "regime"),
                Entrada(
                    "balancete",
                    "Balancete do cliente",
                    "documento:balancete",
                    se_faltar="Envie o balancete na página do cliente",
                ),
                Entrada(
                    "notas",
                    "Notas fiscais importadas",
                    "notas",
                    se_faltar="Importe os XML das notas na página do cliente",
                ),
                Entrada("receita_12m", "Receita bruta dos últimos 12 meses", "pergunta"),
            ),
        ),
        Definicao(
            "revisao_notas",
            "Revisão das notas",
            "Correções de CST, cClassTrib e NCM.",
            True,
            _quatro_etapas(
                "Ler as notas do cliente",
                "Apontar as correções de classificação",
                "Decidir cada correção",
                "Aprovar as correções",
                "#72",
            ),
            (
                Entrada(
                    "notas",
                    "Notas fiscais importadas",
                    "notas",
                    se_faltar="Importe os XML das notas na página do cliente",
                ),
            ),
        ),
        Definicao(
            "conferencia",
            "Conferência de CBS e IBS",
            "Divergências com a apuração do governo, todo mês.",
            True,
            _quatro_etapas(
                "Reunir as notas e a apuração do mês",
                "Comparar com a apuração do governo",
                "Analisar as divergências",
                "Aprovar a conferência",
                "#56",
            ),
            (
                Entrada(
                    "notas",
                    "Notas fiscais importadas",
                    "notas",
                    se_faltar="Importe os XML das notas na página do cliente",
                ),
                Entrada("competencia", "Mês da conferência", "pergunta", "mes"),
            ),
        ),
        Definicao(
            "plano_acao",
            "Plano de ação do cliente",
            "Tarefas com prazo e comunicado ao cliente.",
            True,
            _quatro_etapas(
                "Reunir a análise aprovada do cliente",
                "Montar as tarefas e o comunicado",
                "Ajustar as tarefas e o comunicado",
                "Aprovar o plano",
                "#71",
            ),
            (
                Entrada(
                    "parecer",
                    "Parecer aprovado do cliente",
                    "parecer_aprovado",
                    se_faltar="Aprove antes a simulação do cliente",
                ),
                Entrada(
                    "prazo_comunicado", "Data em que o comunicado deve sair", "pergunta", "data"
                ),
            ),
        ),
    )
}


@dataclass(frozen=True)
class Andamento:
    id: UUID
    escritorio_id: UUID
    cliente_id: UUID | None
    cliente_nome: str | None
    workflow: str
    estado: str
    premissas: dict[str, str]
    versao_premissas: int
    anotacoes: str
    criado_em: datetime
    atualizado_em: datetime


@dataclass(frozen=True)
class EtapaAndamento:
    numero: int
    titulo: str
    quem: str
    aprovacao: bool
    estado: str
    resultado: dict[str, Any]
    arquivos: list[dict[str, Any]]
    regras: list[dict[str, Any]]
    erro: str | None
    nota: str | None
    concluida_em: datetime | None
    concluida_por: str | None
    entra_com: str


@dataclass(frozen=True)
class Pergunta:
    chave: str
    rotulo: str
    formato: str
    resposta: str | None
    respondida_por: str | None
    respondida_em: datetime | None


@dataclass(frozen=True)
class Decisao:
    decisao: str
    usuario: str
    comentario: str
    versao_premissas: int
    criado_em: datetime


@dataclass(frozen=True)
class Detalhe:
    andamento: Andamento
    etapas: list[EtapaAndamento]
    perguntas: list[Pergunta]
    decisoes: list[Decisao]
    motivos_bloqueio: list[str]
    pode_aprovar: bool

    @property
    def situacao(self) -> str:
        return _situacao(self.andamento.estado, [e.estado for e in self.etapas])


@dataclass(frozen=True)
class Resumo:
    id: UUID
    workflow: str
    cliente_id: UUID | None
    cliente_nome: str | None
    estado: str
    situacao: str
    etapa_atual: int
    atualizado_em: datetime


@dataclass
class Resultado:
    """O que uma etapa do agente devolve."""

    estado: Literal["concluida", "aguardando_dados"] = "concluida"
    dados: dict[str, Any] = field(default_factory=dict)
    arquivos: list[dict[str, Any]] = field(default_factory=list)
    regras: list[dict[str, Any]] = field(default_factory=list)
    pendencias: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ContextoEtapa:
    """A etapa roda numa sessão presa ao cliente do andamento (ou ao escritório, na carteira)."""

    con: psycopg.Connection
    usuario: Usuario
    andamento: Andamento
    definicao: Definicao
    etapa: Etapa


Executor = Callable[[ContextoEtapa], Resultado]
_EXECUTORES: dict[tuple[str, int], Executor] = {}


def registrar_etapa(workflow: str, numero: int, executor: Executor) -> None:
    """Liga o trabalho de uma etapa do agente. Cada workflow chama isto para as suas etapas."""
    etapa = CATALOGO[workflow].etapas[numero - 1]
    if etapa.quem != "agente":
        raise ValueError("Só etapa do agente tem executor")
    _EXECUTORES[(workflow, numero)] = executor


# Leitura e escolha ------------------------------------------------------------------------------


def _situacao(estado: str, etapas: list[str]) -> str:
    if estado == "aprovado":
        return "aprovado"
    if all(e == "concluida" for e in etapas[:3]):
        return "aguardando_aprovacao"
    return "em_andamento"


def _definicao(workflow: str) -> Definicao:
    try:
        return CATALOGO[workflow]
    except KeyError:
        raise WorkflowInvalido("Workflow desconhecido") from None


def _andamento(linha: tuple[Any, ...]) -> Andamento:
    return Andamento(*linha)


_ANDAMENTO = (
    "SELECT a.id, a.escritorio_id, a.cliente_id, c.nome, a.workflow, a.estado, a.premissas,"
    " a.versao_premissas, a.anotacoes, a.criado_em, a.atualizado_em"
    " FROM workflow_andamento a LEFT JOIN cliente c ON c.id = a.cliente_id"
)


def _carregar(con: psycopg.Connection, andamento_id: UUID, travar: bool = False) -> Andamento:
    linha = con.execute(
        _ANDAMENTO + " WHERE a.id = %s" + (" FOR UPDATE OF a" if travar else ""), (andamento_id,)
    ).fetchone()
    if linha is None:
        raise WorkflowNaoEncontrado("Workflow não encontrado")
    return _andamento(linha)


def _escalar(con: psycopg.Connection, sql: str, parametros: tuple[Any, ...] = ()) -> Any:
    """Primeira coluna da primeira linha, para consultas que sempre devolvem uma linha."""
    linha = con.execute(sql, parametros).fetchone()
    assert linha is not None
    return linha[0]


def _escopo(
    con: psycopg.Connection, usuario: Usuario, cliente_id: UUID | None = None
) -> Any:  # abrir_sessao devolve um gerenciador de contexto
    return abrir_sessao(con, usuario.escritorio_id, cliente_id)


def listar(con: psycopg.Connection, usuario: Usuario) -> list[Resumo]:
    """Andamentos do escritório: abertos primeiro, depois os aprovados; os mais recentes antes."""
    with _escopo(con, usuario):
        linhas = con.execute(
            "SELECT a.id, a.workflow, a.cliente_id, c.nome, a.estado, a.atualizado_em,"
            " (SELECT array_agg(e.estado ORDER BY e.numero) FROM workflow_etapa e"
            "  WHERE e.andamento_id = a.id)"
            " FROM workflow_andamento a LEFT JOIN cliente c ON c.id = a.cliente_id"
            " ORDER BY (a.estado = 'aprovado'), a.atualizado_em DESC"
        ).fetchall()
    resumos = []
    for id_, wf, cid, cnome, estado, atualizado, etapas in linhas:
        atual = next((i + 1 for i, e in enumerate(etapas) if e != "concluida"), 4)
        resumos.append(
            Resumo(id_, wf, cid, cnome, estado, _situacao(estado, etapas), atual, atualizado)
        )
    return resumos


def _etapas(con: psycopg.Connection, a: Andamento) -> list[EtapaAndamento]:
    d = _definicao(a.workflow)
    linhas = {
        r[0]: r
        for r in con.execute(
            "SELECT e.numero, e.estado, e.resultado, e.fontes, e.erro, e.nota, e.concluida_em,"
            " u.nome FROM workflow_etapa e LEFT JOIN usuario u ON u.id = e.concluida_por"
            " WHERE e.andamento_id = %s",
            (a.id,),
        )
    }
    etapas = []
    for def_ in d.etapas:
        _, estado, resultado, fontes, erro, nota, em, por = linhas[def_.numero]
        etapas.append(
            EtapaAndamento(
                def_.numero, def_.titulo, def_.quem, def_.aprovacao, estado, resultado,
                fontes.get("arquivos", []), fontes.get("regras", []), erro, nota, em, por,
                def_.entra_com,
            )
        )  # fmt: skip
    return etapas


def _entrada(d: Definicao, chave: str, rotulo: str = "") -> Entrada | None:
    """A pergunta do catálogo ou, no diagnóstico, a de um cliente (`regime:<id>`)."""
    prefixo = chave.partition(":")[0]
    if ":" in chave and prefixo == "regime":
        return Entrada(chave, rotulo, "pergunta", "regime")
    if ":" in chave and prefixo == "comprador":
        return Entrada(chave, rotulo, "pergunta", "comprador")
    return next((e for e in d.entradas if e.chave == chave), None)


def _perguntas(con: psycopg.Connection, a: Andamento) -> list[Pergunta]:
    d = _definicao(a.workflow)
    linhas = con.execute(
        "SELECT p.chave, p.rotulo, p.resposta, u.nome, p.respondida_em FROM workflow_pergunta p"
        " LEFT JOIN usuario u ON u.id = p.respondida_por WHERE p.andamento_id = %s"
        " ORDER BY p.chave",
        (a.id,),
    ).fetchall()
    return [
        Pergunta(c, r, e.formato if (e := _entrada(d, c)) else "texto", resp, quem, em)
        for c, r, resp, quem, em in linhas
    ]


def _decisoes(con: psycopg.Connection, a: Andamento) -> list[Decisao]:
    linhas = con.execute(
        "SELECT d.decisao, u.nome, d.comentario, d.versao_premissas, d.criado_em"
        " FROM workflow_decisao d JOIN usuario u ON u.id = d.usuario_id"
        " WHERE d.andamento_id = %s ORDER BY d.seq",
        (a.id,),
    ).fetchall()
    return [Decisao(*linha) for linha in linhas]


def motivos_para_nao_aprovar(
    andamento: Andamento, etapas: list[EtapaAndamento], perguntas: list[Pergunta]
) -> list[str]:
    """Por que ainda não dá para aprovar, em frases para a tela. Vazio quando pode."""
    if andamento.estado == "aprovado":
        return ["Este andamento já está aprovado"]
    motivos: list[str] = []
    for e in etapas[:3]:
        if e.estado == "concluida":
            continue
        if e.estado == "indisponivel":
            motivos.append(
                f"A etapa {e.numero} ({e.titulo}) ainda não está disponível (tarefa {e.entra_com})"
            )
        elif e.estado == "falhou":
            motivos.append(f"A etapa {e.numero} ({e.titulo}) falhou; execute de novo")
        elif e.estado == "aguardando_dados":
            motivos.append(f"A etapa {e.numero} ({e.titulo}) aguarda dados")
        elif e.estado == "em_execucao":
            motivos.append(f"A etapa {e.numero} ({e.titulo}) ainda está rodando")
        else:
            motivos.append(f"A etapa {e.numero} ({e.titulo}) ainda não foi concluída")
    motivos += [f"Falta responder: {p.rotulo}" for p in perguntas if p.resposta is None]
    return motivos


def obter(con: psycopg.Connection, usuario: Usuario, andamento_id: UUID) -> Detalhe:
    with _escopo(con, usuario):
        a = _carregar(con, andamento_id)
        etapas, perguntas, decisoes = _etapas(con, a), _perguntas(con, a), _decisoes(con, a)
    motivos = motivos_para_nao_aprovar(a, etapas, perguntas)
    return Detalhe(
        a, etapas, perguntas, decisoes, motivos, not motivos and pode(usuario.papel, Acao.APROVAR)
    )


# Começar e retomar ------------------------------------------------------------------------------


def iniciar(
    con: psycopg.Connection, usuario: Usuario, workflow: str, cliente_id: UUID | None
) -> tuple[UUID, bool]:
    """Começa um andamento ou, se já há um aberto para o mesmo cliente, devolve o existente."""
    exigir(usuario, Acao.USAR)
    d = _definicao(workflow)
    if d.por_cliente and cliente_id is None:
        raise WorkflowInvalido("Escolha o cliente")
    if not d.por_cliente:
        cliente_id = None
    with _escopo(con, usuario):
        if (
            cliente_id is not None
            and con.execute(
                "SELECT 1 FROM cliente WHERE id = %s AND arquivado_em IS NULL", (cliente_id,)
            ).fetchone()
            is None
        ):
            raise WorkflowInvalido("Cliente não encontrado")
        existente = con.execute(
            "SELECT id FROM workflow_andamento WHERE workflow = %s AND estado = 'em_andamento'"
            " AND cliente_id IS NOT DISTINCT FROM %s",
            (workflow, cliente_id),
        ).fetchone()
        if existente:
            return existente[0], False
        novo: UUID = _escalar(
            con,
            "INSERT INTO workflow_andamento (escritorio_id, cliente_id, workflow, criado_por)"
            " VALUES (%s, %s, %s, %s) RETURNING id",
            (usuario.escritorio_id, cliente_id, workflow, usuario.id),
        )
        for e in d.etapas:
            con.execute(
                "INSERT INTO workflow_etapa (andamento_id, escritorio_id, cliente_id, numero)"
                " VALUES (%s, %s, %s, %s)",
                (novo, usuario.escritorio_id, cliente_id, e.numero),
            )
        for entrada in d.entradas:
            if entrada.origem == "pergunta":
                _garantir_pergunta(con, novo, usuario.escritorio_id, cliente_id, entrada)
    return novo, True


def _garantir_pergunta(
    con: psycopg.Connection,
    andamento_id: UUID,
    escritorio_id: UUID,
    cliente_id: UUID | None,
    e: Entrada,
) -> None:
    con.execute(
        "INSERT INTO workflow_pergunta (andamento_id, escritorio_id, cliente_id, chave, rotulo)"
        " VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (andamento_id, escritorio_id, cliente_id, e.chave, e.rotulo),
    )


_MES = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _validar_resposta(entrada: Entrada, resposta: str) -> str:
    texto = " ".join(resposta.split())
    if not texto:
        raise WorkflowInvalido("Escreva a resposta")
    if len(texto) > 300:
        raise WorkflowInvalido("A resposta é longa demais")
    if entrada.formato == "regime" and texto not in REGIMES:
        raise WorkflowInvalido("Escolha um regime da lista")
    if entrada.formato == "comprador" and texto not in COMPRADORES:
        raise WorkflowInvalido("Escolha uma resposta da lista")
    if entrada.formato == "mes" and not _MES.match(texto):
        raise WorkflowInvalido("Informe o mês no formato AAAA-MM")
    if entrada.formato == "data":
        try:
            date.fromisoformat(texto)
        except ValueError:
            raise WorkflowInvalido("Informe a data no formato AAAA-MM-DD") from None
    return texto


def responder(
    con: psycopg.Connection, usuario: Usuario, andamento_id: UUID, chave: str, resposta: str
) -> None:
    """Guarda a resposta. Se o andamento já estava aprovado e a resposta mudou, a aprovação cai."""
    exigir(usuario, Acao.USAR)
    with _escopo(con, usuario):
        a = _carregar(con, andamento_id, travar=True)
        d = _definicao(a.workflow)
        atual = con.execute(
            "SELECT resposta, rotulo FROM workflow_pergunta WHERE andamento_id = %s AND chave = %s",
            (andamento_id, chave),
        ).fetchone()
        if atual is None:
            conhecida = _entrada(d, chave) is not None
            raise WorkflowInvalido(
                "Esta pergunta ainda não foi feita" if conhecida else "Pergunta desconhecida"
            )
        entrada = _entrada(d, chave, atual[1])
        if entrada is None:
            raise WorkflowInvalido("Pergunta desconhecida")
        texto = _validar_resposta(entrada, resposta)
        con.execute(
            "UPDATE workflow_pergunta SET resposta = %s, respondida_por = %s, respondida_em = now()"
            " WHERE andamento_id = %s AND chave = %s",
            (texto, usuario.id, andamento_id, chave),
        )
        if atual[0] != texto and (atual[0] is not None or a.estado == "aprovado"):
            _premissa_mudou(con, usuario, a, f"Resposta alterada: {entrada.rotulo}")
        if atual[0] != texto and d.recalcula_ao_responder:
            con.execute(
                "UPDATE workflow_etapa SET estado = 'pendente', concluida_em = NULL,"
                " concluida_por = NULL"
                " WHERE andamento_id = %s AND numero = 3 AND estado = 'concluida'",
                (andamento_id,),
            )


def salvar(
    con: psycopg.Connection,
    usuario: Usuario,
    andamento_id: UUID,
    *,
    anotacoes: str | None = None,
    premissas: dict[str, str] | None = None,
) -> None:
    """ "Salvar e sair": guarda anotações e premissas. Mudar uma premissa pede nova aprovação."""
    exigir(usuario, Acao.USAR)
    if anotacoes is not None and len(anotacoes) > 5000:
        raise WorkflowInvalido("As anotações são longas demais")
    if premissas is not None:
        if len(premissas) > 30 or any(
            len(k) > 60 or len(str(v)) > 300 for k, v in premissas.items()
        ):
            raise WorkflowInvalido("As premissas são grandes demais")
        premissas = {str(k): str(v) for k, v in premissas.items()}
    with _escopo(con, usuario):
        a = _carregar(con, andamento_id, travar=True)
        if anotacoes is not None:
            con.execute(
                "UPDATE workflow_andamento SET anotacoes = %s, atualizado_em = now() WHERE id = %s",
                (anotacoes, andamento_id),
            )
        if premissas is not None and premissas != a.premissas:
            con.execute(
                "UPDATE workflow_andamento SET premissas = %s WHERE id = %s",
                (Jsonb(premissas), andamento_id),
            )
            mudadas = sorted(
                k
                for k in premissas.keys() | a.premissas.keys()
                if premissas.get(k) != a.premissas.get(k)
            )
            _premissa_mudou(con, usuario, a, "Premissa alterada: " + ", ".join(mudadas))


def _premissa_mudou(con: psycopg.Connection, usuario: Usuario, a: Andamento, motivo: str) -> None:
    """Sobe a versão das premissas; se o andamento estava aprovado, a aprovação deixa de valer."""
    versao: int = _escalar(
        con,
        "UPDATE workflow_andamento SET versao_premissas = versao_premissas + 1,"
        " atualizado_em = now() WHERE id = %s RETURNING versao_premissas",
        (a.id,),
    )
    if a.estado == "aprovado":
        _reabrir(con, a.id)
        _registrar(con, usuario, a, "invalidado", f"{motivo}. Nova aprovação necessária", versao)


def _reabrir(con: psycopg.Connection, andamento_id: UUID) -> None:
    con.execute(
        "UPDATE workflow_andamento SET estado = 'em_andamento', atualizado_em = now()"
        " WHERE id = %s",
        (andamento_id,),
    )
    con.execute(
        "UPDATE workflow_etapa SET estado = 'pendente', concluida_em = NULL, concluida_por = NULL"
        " WHERE andamento_id = %s AND numero = 4",
        (andamento_id,),
    )


def _registrar(
    con: psycopg.Connection,
    usuario: Usuario,
    a: Andamento,
    decisao: str,
    comentario: str,
    versao: int,
) -> None:
    con.execute(
        "INSERT INTO workflow_decisao (andamento_id, escritorio_id, cliente_id, decisao,"
        " usuario_id,"
        " comentario, versao_premissas) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (a.id, a.escritorio_id, a.cliente_id, decisao, usuario.id, comentario, versao),
    )


# Etapas do agente (tarefa que sobrevive a reinício) ---------------------------------------------


def _escopo_do_andamento(con: psycopg.Connection, usuario: Usuario, a: Andamento) -> Any:
    return abrir_sessao(con, usuario.escritorio_id, a.cliente_id)


def iniciar_etapa(
    con: psycopg.Connection, usuario: Usuario, andamento_id: UUID, numero: int
) -> Literal["reservada", "indisponivel", "ja_rodando"]:
    """Reserva a etapa do agente e grava a reserva, para valer em qualquer processo.

    Quem recebe "reservada" deve chamar `rodar_etapa`. Veja `_reservar_etapa` para as regras.
    """
    resultado = _reservar_etapa(con, usuario, andamento_id, numero)
    con.commit()
    return resultado


def _reservar_etapa(
    con: psycopg.Connection, usuario: Usuario, andamento_id: UUID, numero: int
) -> Literal["reservada", "indisponivel", "ja_rodando"]:
    """Reserva a etapa do agente para rodar. Quem recebe "reservada" deve chamar `rodar_etapa`.

    Etapa já concluída pode rodar de novo (as seguintes voltam a pendente). Reserva vencida, de um
    processo que caiu, é retomada.
    """
    exigir(usuario, Acao.USAR)
    with _escopo(con, usuario):
        a = _carregar(con, andamento_id, travar=True)
        d = _definicao(a.workflow)
        if not 1 <= numero <= 4 or d.etapas[numero - 1].quem != "agente":
            raise WorkflowInvalido("Esta etapa não é do agente")
        if a.estado == "aprovado":
            raise EstadoIncompativel("Desfaça a aprovação antes de rodar uma etapa de novo")
        etapas = _etapas(con, a)
        anterior = etapas[numero - 2] if numero > 1 else None
        if anterior is not None and anterior.estado != "concluida":
            raise EstadoIncompativel(f"Conclua antes a etapa {anterior.numero}: {anterior.titulo}")
        if (a.workflow, numero) not in _EXECUTORES:
            con.execute(
                "UPDATE workflow_etapa SET estado = 'indisponivel', erro = %s"
                " WHERE andamento_id = %s AND numero = %s",
                (
                    f"Esta etapa entra com a tarefa {d.etapas[numero - 1].entra_com}",
                    andamento_id,
                    numero,
                ),
            )
            return "indisponivel"
        reservada = con.execute(
            "UPDATE workflow_etapa SET estado = 'em_execucao', reservada_ate = now() + %s,"
            " tentativas = tentativas + 1, erro = NULL"
            " WHERE andamento_id = %s AND numero = %s"
            " AND (estado <> 'em_execucao' OR reservada_ate IS NULL OR reservada_ate < now())",
            (RESERVA, andamento_id, numero),
        )
        if reservada.rowcount != 1:
            return "ja_rodando"
        # Rodar de novo invalida o que veio depois: o contador revê com o resultado novo.
        con.execute(
            "UPDATE workflow_etapa SET estado = 'pendente', concluida_em = NULL,"
            " concluida_por = NULL"
            " WHERE andamento_id = %s AND numero > %s AND numero < 4",
            (andamento_id, numero),
        )
    return "reservada"


def rodar_etapa(con: psycopg.Connection, usuario: Usuario, andamento_id: UUID, numero: int) -> None:
    """Executa a etapa já reservada e grava o resultado. Nunca levanta: a falha vira `falhou`."""
    try:
        with _escopo(con, usuario):
            a = _carregar(con, andamento_id)
        d = _definicao(a.workflow)
        executor = _EXECUTORES[(a.workflow, numero)]
        with _escopo_do_andamento(con, usuario, a):
            resultado = executor(ContextoEtapa(con, usuario, a, d, d.etapas[numero - 1]))
        _gravar_resultado(con, usuario, a, numero, resultado)
        con.commit()
    except Exception as e:  # a tarefa roda longe do pedido: o erro vai para a etapa e para o log
        log.exception("Falha na etapa %s do andamento %s", numero, andamento_id)
        con.rollback()
        with _escopo(con, usuario):
            con.execute(
                "UPDATE workflow_etapa SET estado = 'falhou', erro = %s, reservada_ate = NULL"
                " WHERE andamento_id = %s AND numero = %s AND estado = 'em_execucao'",
                (f"Não foi possível concluir ({type(e).__name__})", andamento_id, numero),
            )
        con.commit()


def _gravar_resultado(
    con: psycopg.Connection, usuario: Usuario, a: Andamento, numero: int, r: Resultado
) -> None:
    dados = {**r.dados, "pendencias": r.pendencias} if r.pendencias else r.dados
    with _escopo(con, usuario):
        con.execute(
            "UPDATE workflow_etapa SET estado = %s, resultado = %s, fontes = %s,"
            " reservada_ate = NULL,"
            " erro = NULL, concluida_em = CASE WHEN %s = 'concluida' THEN now() END,"
            " concluida_por = CASE WHEN %s = 'concluida' THEN %s END"
            " WHERE andamento_id = %s AND numero = %s AND estado = 'em_execucao'",
            (r.estado, Jsonb(dados), Jsonb({"arquivos": r.arquivos, "regras": r.regras}),
             r.estado, r.estado, usuario.id, a.id, numero),
        )  # fmt: skip
        con.execute("UPDATE workflow_andamento SET atualizado_em = now() WHERE id = %s", (a.id,))


def etapas_vencidas(con: psycopg.Connection, usuario: Usuario) -> list[tuple[UUID, int]]:
    """Etapas cuja reserva venceu: o processo que as rodava caiu. Quem chama deve retomá-las."""
    with _escopo(con, usuario):
        return [
            (r[0], r[1])
            for r in con.execute(
                "SELECT andamento_id, numero FROM workflow_etapa"
                " WHERE estado = 'em_execucao' AND reservada_ate < now()"
            )
        ]


def concluir_etapa(
    con: psycopg.Connection, usuario: Usuario, andamento_id: UUID, numero: int, nota: str = ""
) -> None:
    """Etapa que é decisão do contador (não a aprovação final): ele marca que conferiu."""
    exigir(usuario, Acao.USAR)
    if len(nota) > 2000:
        raise WorkflowInvalido("A nota é longa demais")
    with _escopo(con, usuario):
        a = _carregar(con, andamento_id, travar=True)
        d = _definicao(a.workflow)
        if (
            not 1 <= numero <= 4
            or d.etapas[numero - 1].quem != "contador"
            or d.etapas[numero - 1].aprovacao
        ):
            raise WorkflowInvalido("Esta etapa não é uma decisão do contador antes da aprovação")
        if a.estado == "aprovado":
            raise EstadoIncompativel("Desfaça a aprovação antes de mudar uma etapa")
        etapas = _etapas(con, a)
        if etapas[numero - 2].estado != "concluida":
            raise EstadoIncompativel(
                f"Conclua antes a etapa {numero - 1}: {etapas[numero - 2].titulo}"
            )
        abertas = [p.rotulo for p in _perguntas(con, a) if p.resposta is None]
        if abertas:
            raise EstadoIncompativel("Falta responder: " + "; ".join(abertas))
        con.execute(
            "UPDATE workflow_etapa SET estado = 'concluida', nota = %s, concluida_em = now(),"
            " concluida_por = %s, erro = NULL WHERE andamento_id = %s AND numero = %s",
            (nota.strip() or None, usuario.id, andamento_id, numero),
        )
        con.execute(
            "UPDATE workflow_andamento SET atualizado_em = now() WHERE id = %s", (andamento_id,)
        )


# Aprovação do contador --------------------------------------------------------------------------


def aprovar(con: psycopg.Connection, usuario: Usuario, andamento_id: UUID) -> None:
    """Só o contador responsável aprova, e só sem pendência. Fica registrado quem e quando."""
    exigir(usuario, Acao.APROVAR)
    with _escopo(con, usuario):
        a = _carregar(con, andamento_id, travar=True)
        motivos = motivos_para_nao_aprovar(a, _etapas(con, a), _perguntas(con, a))
        if motivos:
            raise EstadoIncompativel("Ainda não dá para aprovar: " + "; ".join(motivos))
        con.execute(
            "UPDATE workflow_andamento SET estado = 'aprovado', atualizado_em = now()"
            " WHERE id = %s",
            (andamento_id,),
        )
        con.execute(
            "UPDATE workflow_etapa SET estado = 'concluida', concluida_em = now(),"
            " concluida_por = %s"
            " WHERE andamento_id = %s AND numero = 4",
            (usuario.id, andamento_id),
        )
        _registrar(con, usuario, a, "aprovado", "", a.versao_premissas)


def devolver(
    con: psycopg.Connection, usuario: Usuario, andamento_id: UUID, comentario: str
) -> None:
    """Volta o trabalho para ajuste, com o comentário do contador. A etapa 3 precisa ser refeita."""
    exigir(usuario, Acao.APROVAR)
    texto = comentario.strip()
    if not texto:
        raise WorkflowInvalido("Escreva o que precisa ser ajustado")
    if len(texto) > 2000:
        raise WorkflowInvalido("O comentário é longo demais")
    with _escopo(con, usuario):
        a = _carregar(con, andamento_id, travar=True)
        etapas = _etapas(con, a)
        if a.estado == "aprovado":
            raise EstadoIncompativel(
                "Este andamento já está aprovado; desfaça a aprovação para devolver"
            )
        if any(e.estado != "concluida" for e in etapas[:3]):
            raise EstadoIncompativel(
                "Só se devolve para ajuste um trabalho que já chegou à aprovação"
            )
        con.execute(
            "UPDATE workflow_etapa SET estado = 'pendente', concluida_em = NULL,"
            " concluida_por = NULL"
            " WHERE andamento_id = %s AND numero = 3",
            (andamento_id,),
        )
        con.execute(
            "UPDATE workflow_andamento SET atualizado_em = now() WHERE id = %s", (andamento_id,)
        )
        _registrar(con, usuario, a, "devolvido", texto, a.versao_premissas)


def desfazer_aprovacao(
    con: psycopg.Connection, usuario: Usuario, andamento_id: UUID, motivo: str
) -> None:
    """Tira a aprovação, com o motivo registrado. Enquanto isso, nada pode ser exportado."""
    exigir(usuario, Acao.APROVAR)
    texto = motivo.strip()
    if not texto:
        raise WorkflowInvalido("Escreva o motivo")
    if len(texto) > 2000:
        raise WorkflowInvalido("O motivo é longo demais")
    with _escopo(con, usuario):
        a = _carregar(con, andamento_id, travar=True)
        if a.estado != "aprovado":
            raise EstadoIncompativel("Este andamento não está aprovado")
        _reabrir(con, andamento_id)
        _registrar(con, usuario, a, "desfeito", texto, a.versao_premissas)


def exigir_aprovado(con: psycopg.Connection, usuario: Usuario, andamento_id: UUID) -> Andamento:
    """Porta de saída: tudo que exporta ou envia o resultado passa por aqui antes.

    Vale só a aprovação dada para as premissas atuais; a desfeita ou a de premissa antiga não vale.
    """
    with _escopo(con, usuario):
        a = _carregar(con, andamento_id)
        ultima = con.execute(
            "SELECT decisao, versao_premissas FROM workflow_decisao WHERE andamento_id = %s"
            " ORDER BY seq DESC LIMIT 1",
            (andamento_id,),
        ).fetchone()
    if a.estado != "aprovado" or ultima is None or ultima != ("aprovado", a.versao_premissas):
        raise NaoAprovado("O contador responsável ainda não aprovou este trabalho")
    return a


def aguardando_aprovacao(con: psycopg.Connection, usuario: Usuario) -> list[Resumo]:
    """Para a Carteira: o que está pronto e espera a decisão do contador."""
    return [r for r in listar(con, usuario) if r.situacao == "aguardando_aprovacao"]


# Primeira etapa de todo workflow: reunir os dados -----------------------------------------------


def _documentos(con: psycopg.Connection, cliente_id: UUID, tipo: str) -> list[dict[str, Any]]:
    linhas = con.execute(
        "SELECT id, nome, tipo, competencia, hash_sha256 FROM documento"
        " WHERE cliente_id = %s AND tipo = %s ORDER BY competencia DESC, nome",
        (cliente_id, tipo),
    ).fetchall()
    return [
        {"id": str(i), "nome": n, "tipo": t, "competencia": c.isoformat(), "hash": h}
        for i, n, t, c, h in linhas
    ]


def reunir_dados(ctx: ContextoEtapa) -> Resultado:
    """Procura cada dado nos arquivos do cliente e só pergunta o que não achou."""
    con, a = ctx.con, ctx.andamento
    r = Resultado()
    respostas = {p.chave: p.resposta for p in _perguntas(con, a)}
    for e in ctx.definicao.entradas:
        achado: Any = None
        if e.origem == "pergunta":
            achado = respostas.get(e.chave)
        elif a.cliente_id is None:
            raise WorkflowInvalido("Este dado pede um cliente")
        elif e.origem == "cliente.regime":
            achado = _escalar(con, "SELECT regime FROM cliente WHERE id = %s", (a.cliente_id,))
            if achado is None:
                _garantir_pergunta(con, a.id, a.escritorio_id, a.cliente_id, e)
                achado = respostas.get(e.chave)
        elif e.origem.startswith("documento:"):
            docs = _documentos(con, a.cliente_id, e.origem.split(":", 1)[1])
            r.arquivos += docs
            achado = len(docs) or None
        elif e.origem == "notas":
            achado = (
                _escalar(
                    con, "SELECT count(*) FROM nota_fiscal WHERE cliente_id = %s", (a.cliente_id,)
                )
                or None
            )
        elif e.origem == "parecer_aprovado":
            achado = (
                _escalar(
                    con,
                    "SELECT count(*) FROM artefato WHERE cliente_id = %s AND estado = 'aprovado'",
                    (a.cliente_id,),
                )
                or None
            )
        if achado is not None:
            r.dados[e.chave] = achado
        elif e.origem == "pergunta" or e.origem == "cliente.regime":
            r.pendencias.append(f"Responda: {e.rotulo}")
        else:
            r.pendencias.append(e.se_faltar or f"Falta: {e.rotulo}")
    if r.pendencias:
        r.estado = "aguardando_dados"
    return r


for _wf in CATALOGO:
    if CATALOGO[_wf].por_cliente:  # o diagnóstico reúne a carteira em banco.diagnostico
        registrar_etapa(_wf, 1, reunir_dados)
