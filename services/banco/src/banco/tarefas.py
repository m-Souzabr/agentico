"""O trabalho do contador: tarefas com prazo, pedidos de documento e orientações registradas."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

import psycopg

from banco.autenticacao import Acao, Usuario, exigir
from banco.sessao import abrir_sessao

TIPOS = ("documento", "inconsistencia", "adequacao", "legislacao", "outra")
ESTADOS = ("aberta", "concluida", "dispensada")
ORIGENS_DA_ORIENTACAO = ("contador", "assistente", "plano")

# O que toda adequação à reforma pede, por regime. Sem prazo nem alíquota: isso é regra fiscal.
_COMUM = (
    "Atualizar o emissor de notas para os campos de IBS e CBS",
    "Revisar NCM, CST e cClassTrib dos produtos e serviços",
    "Revisar contratos de longo prazo: cláusula de preço e de tributos",
    "Conferir o cadastro de fornecedores e se as compras dão crédito",
)
CHECKLIST: dict[str, tuple[str, ...]] = {
    "simples": (
        *_COMUM,
        "Avaliar se vale recolher IBS e CBS fora do DAS",
        "Explicar aos clientes empresariais o crédito que a compra gera",
    ),
    "presumido": (
        *_COMUM,
        "Rever a formação de preço com IBS e CBS",
        "Preparar o caixa para o recolhimento no pagamento (split payment)",
        "Organizar as compras para aproveitar o crédito",
    ),
    "real": (
        *_COMUM,
        "Rever a formação de preço com IBS e CBS",
        "Preparar o caixa para o recolhimento no pagamento (split payment)",
        "Levantar o saldo de créditos de PIS e Cofins",
    ),
}


class TarefaInvalida(ValueError):
    """A mensagem é para o usuário."""


@dataclass(frozen=True)
class NovaTarefa:
    titulo: str
    tipo: str = "outra"
    cliente_id: UUID | None = None
    detalhe: str = ""
    prazo: date | None = None
    chave: str | None = None


@dataclass(frozen=True)
class Tarefa:
    id: UUID
    cliente_id: UUID | None
    cliente_nome: str | None
    tipo: str
    titulo: str
    detalhe: str
    prazo: date | None
    estado: str
    automatica: bool
    criado_em: datetime
    encerrada_em: datetime | None
    encerrada_por: str | None


@dataclass(frozen=True)
class Orientacao:
    id: UUID
    texto: str
    origem: str
    autor: str
    criado_em: datetime


def incluir(
    con: psycopg.Connection,
    escritorio_id: UUID,
    novas: Sequence[NovaTarefa],
    criado_por: UUID | None = None,
) -> int:
    """Grava as tarefas; a que tem chave repetida já existe (mesmo encerrada) e fica como está."""
    criadas = 0
    for t in novas:
        titulo = " ".join(t.titulo.split())
        if not titulo:
            raise TarefaInvalida("Escreva o que precisa ser feito")
        if len(titulo) > 300 or len(t.detalhe) > 4000:
            raise TarefaInvalida("O texto da tarefa é longo demais")
        if t.tipo not in TIPOS:
            raise TarefaInvalida("Tipo de tarefa inválido")
        criadas += con.execute(
            "INSERT INTO tarefa (escritorio_id, cliente_id, tipo, titulo, detalhe, prazo, chave,"
            " criado_por) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (escritorio_id, chave) DO NOTHING",
            (escritorio_id, t.cliente_id, t.tipo, titulo, t.detalhe.strip(), t.prazo, t.chave,
             criado_por),
        ).rowcount  # fmt: skip
    return criadas


def criar(con: psycopg.Connection, usuario: Usuario, novas: Sequence[NovaTarefa]) -> int:
    exigir(usuario, Acao.USAR)
    with abrir_sessao(con, usuario.escritorio_id):
        for cliente_id in {t.cliente_id for t in novas if t.cliente_id}:
            _exigir_cliente(con, cliente_id)
        return incluir(con, usuario.escritorio_id, novas, usuario.id)


def _exigir_cliente(con: psycopg.Connection, cliente_id: UUID) -> str | None:
    linha = con.execute(
        "SELECT regime FROM cliente WHERE id = %s AND arquivado_em IS NULL", (cliente_id,)
    ).fetchone()
    if linha is None:
        raise TarefaInvalida("Cliente não encontrado")
    return linha[0]  # type: ignore[no-any-return]


def criar_checklist(con: psycopg.Connection, usuario: Usuario, cliente_id: UUID) -> int:
    """Abre o checklist de adequação do regime do cliente. Repetir só completa o que falta."""
    exigir(usuario, Acao.USAR)
    with abrir_sessao(con, usuario.escritorio_id):
        regime = _exigir_cliente(con, cliente_id)
        if regime is None:
            raise TarefaInvalida("Informe o regime do cliente antes de criar o checklist")
        return incluir(
            con,
            usuario.escritorio_id,
            [
                NovaTarefa(item, "adequacao", cliente_id, chave=f"checklist:{cliente_id}:{item}")
                for item in CHECKLIST[regime]
            ],
            usuario.id,
        )


def mudar(
    con: psycopg.Connection,
    usuario: Usuario,
    tarefa_id: UUID,
    *,
    estado: str | None = None,
    prazo: date | None = None,
    mudar_prazo: bool = False,
) -> None:
    """Conclui, dispensa, reabre ou muda o prazo."""
    exigir(usuario, Acao.USAR)
    if estado is not None and estado not in ESTADOS:
        raise TarefaInvalida("Situação inválida")
    with abrir_sessao(con, usuario.escritorio_id):
        achou = con.execute("SELECT 1 FROM tarefa WHERE id = %s FOR UPDATE", (tarefa_id,))
        if achou.fetchone() is None:
            raise TarefaInvalida("Tarefa não encontrada")
        if estado is not None:
            encerrada = estado != "aberta"
            con.execute(
                "UPDATE tarefa SET estado = %s, encerrada_em = CASE WHEN %s THEN now() END,"
                " encerrada_por = %s WHERE id = %s",
                (estado, encerrada, usuario.id if encerrada else None, tarefa_id),
            )
        if mudar_prazo:
            con.execute("UPDATE tarefa SET prazo = %s WHERE id = %s", (prazo, tarefa_id))


def listar(
    con: psycopg.Connection, usuario: Usuario, cliente_id: UUID | None = None
) -> list[Tarefa]:
    """Abertas primeiro, pelo prazo; depois as encerradas mais recentes."""
    with abrir_sessao(con, usuario.escritorio_id, cliente_id):
        linhas = con.execute(
            "SELECT t.id, t.cliente_id, c.nome, t.tipo, t.titulo, t.detalhe, t.prazo, t.estado,"
            " t.chave IS NOT NULL, t.criado_em, t.encerrada_em, u.nome"
            " FROM tarefa t LEFT JOIN cliente c ON c.id = t.cliente_id"
            " LEFT JOIN usuario u ON u.id = t.encerrada_por"
            " WHERE c.arquivado_em IS NULL"
            " ORDER BY t.estado <> 'aberta', t.encerrada_em DESC, t.prazo NULLS LAST, t.criado_em,"
            " t.titulo LIMIT 1000"
        ).fetchall()
    return [Tarefa(*linha) for linha in linhas]


# Pendências que o app acha sozinho --------------------------------------------------------------


def _pendencias(con: psycopg.Connection) -> list[NovaTarefa]:
    novas: list[NovaTarefa] = []
    for cid, regime, balancete, xml, numeros, das in con.execute(
        "SELECT c.id, c.regime,"
        " EXISTS (SELECT 1 FROM documento d WHERE d.cliente_id = c.id AND d.tipo = 'balancete'),"
        " EXISTS (SELECT 1 FROM documento d WHERE d.cliente_id = c.id AND d.tipo = 'xml'),"
        " EXISTS (SELECT 1 FROM cliente_mes m WHERE m.cliente_id = c.id AND m.compras IS NOT NULL),"
        " EXISTS (SELECT 1 FROM documento d WHERE d.cliente_id = c.id AND d.tipo = 'pgdas')"
        " FROM cliente c WHERE c.arquivado_em IS NULL"
    ).fetchall():
        pedidos: list[tuple[str, str, str]] = []
        if not balancete:
            pedidos.append(("documento", "balancete", "Pedir o balancete dos últimos 12 meses"))
        elif not numeros:
            pedidos.append(("inconsistencia", "numeros", "O balancete não trouxe as compras"))
        if not xml:
            pedidos.append(("documento", "xml", "Pedir os XML das notas emitidas e recebidas"))
        if regime == "simples" and not das:
            pedidos.append(("documento", "pgdas", "Pedir o extrato do PGDAS-D"))
        if regime is None:
            pedidos.append(("inconsistencia", "regime", "Informar o regime tributário"))
        novas += [
            NovaTarefa(titulo, tipo, cid, chave=f"auto:{nome}:{cid}")
            for tipo, nome, titulo in pedidos
        ]
    for cid, mes, avisos in con.execute(
        "SELECT DISTINCT ON (m.cliente_id, m.competencia) m.cliente_id, m.competencia,"
        " m.detalhes->'avisos' FROM cliente_mes m JOIN cliente c ON c.id = m.cliente_id"
        " WHERE c.arquivado_em IS NULL ORDER BY m.cliente_id, m.competencia, m.criado_em DESC"
    ).fetchall():
        if avisos:
            novas.append(
                NovaTarefa(
                    f"Conferir os números de {mes:%m/%Y}", "inconsistencia", cid,
                    "\n".join(avisos)[:4000], chave=f"auto:mes:{cid}:{mes:%Y-%m}",
                )
            )  # fmt: skip
    for cid, mes, n in con.execute(
        "SELECT n.cliente_id, date_trunc('month', n.emissao)::date, count(*) FROM nota_fiscal n"
        " JOIN cliente c ON c.id = n.cliente_id WHERE c.arquivado_em IS NULL"
        " AND jsonb_array_length(n.divergencias) > 0 GROUP BY 1, 2"
    ).fetchall():
        novas.append(
            NovaTarefa(
                f"Conferir {n} {'nota' if n == 1 else 'notas'} de {mes:%m/%Y} com total diferente",
                "inconsistencia", cid, chave=f"auto:totais:{cid}:{mes:%Y-%m}",
            )
        )  # fmt: skip
    return novas


def sincronizar(
    con: psycopg.Connection, escritorio_id: UUID, criado_por: UUID | None = None
) -> tuple[int, int]:
    """Abre tarefa para o que falta e conclui a que se resolveu. Devolve (abertas, resolvidas).

    A tarefa que o contador encerrou não volta enquanto a pendência for a mesma.
    """
    with abrir_sessao(con, escritorio_id):
        novas = _pendencias(con)
        abertas = incluir(con, escritorio_id, novas, criado_por)
        resolvidas = con.execute(
            "UPDATE tarefa SET estado = 'concluida', encerrada_em = now()"
            " WHERE estado = 'aberta' AND starts_with(chave, 'auto:') AND NOT chave = ANY(%s)",
            ([t.chave for t in novas],),
        ).rowcount
    return abertas, resolvidas


# Orientações ------------------------------------------------------------------------------------


def registrar_orientacao(
    con: psycopg.Connection,
    usuario: Usuario,
    cliente_id: UUID,
    texto: str,
    origem: str = "contador",
) -> UUID:
    exigir(usuario, Acao.USAR)
    texto = texto.strip()
    if not texto:
        raise TarefaInvalida("Escreva a orientação")
    if len(texto) > 10000:
        raise TarefaInvalida("A orientação é longa demais")
    if origem not in ORIGENS_DA_ORIENTACAO:
        raise TarefaInvalida("Origem inválida")
    with abrir_sessao(con, usuario.escritorio_id):
        _exigir_cliente(con, cliente_id)
        linha = con.execute(
            "INSERT INTO orientacao (escritorio_id, cliente_id, texto, origem, criado_por)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (usuario.escritorio_id, cliente_id, texto, origem, usuario.id),
        ).fetchone()
    assert linha is not None
    novo: UUID = linha[0]
    return novo


def listar_orientacoes(
    con: psycopg.Connection, usuario: Usuario, cliente_id: UUID
) -> list[Orientacao]:
    with abrir_sessao(con, usuario.escritorio_id, cliente_id):
        linhas: list[tuple[Any, ...]] = con.execute(
            "SELECT o.id, o.texto, o.origem, u.nome, o.criado_em FROM orientacao o"
            " JOIN usuario u ON u.id = o.criado_por ORDER BY o.criado_em DESC, o.id"
        ).fetchall()
    return [Orientacao(*linha) for linha in linhas]
