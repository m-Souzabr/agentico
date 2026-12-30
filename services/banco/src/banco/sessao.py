from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg

_DEFINIR = (
    "SELECT set_config('app.escritorio_id', %s, true), set_config('app.cliente_id', %s, true)"
)
_LER = "SELECT current_setting('app.escritorio_id', true), current_setting('app.cliente_id', true)"


@contextmanager
def abrir_sessao(
    conexao: psycopg.Connection,
    escritorio_id: UUID,
    cliente_id: UUID | None = None,
) -> Iterator[psycopg.Connection]:
    """Abre uma transação limitada a um escritório e, se informado, a um único cliente.

    As políticas de segurança por linha leem estas duas variáveis. Sem escritório,
    nenhuma linha é visível. Com cliente, só aparecem dados daquele cliente.
    Ao sair, o escopo anterior é restaurado, mesmo que já houvesse transação aberta.
    """
    anterior = conexao.execute(_LER).fetchone()
    antes = (anterior[0] or "", anterior[1] or "") if anterior else ("", "")
    try:
        with conexao.transaction():
            conexao.execute(_DEFINIR, (str(escritorio_id), str(cliente_id) if cliente_id else ""))
            yield conexao
    finally:
        conexao.execute(_DEFINIR, antes)
