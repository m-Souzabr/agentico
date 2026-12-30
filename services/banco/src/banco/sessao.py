from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg


@contextmanager
def abrir_sessao(
    conexao: psycopg.Connection,
    escritorio_id: UUID,
    cliente_id: UUID | None = None,
) -> Iterator[psycopg.Connection]:
    """Abre uma transação limitada a um escritório e, se informado, a um único cliente.

    As políticas de segurança por linha leem estas duas variáveis. Sem escritório,
    nenhuma linha é visível. Com cliente, só aparecem dados daquele cliente.
    """
    with conexao.transaction():
        conexao.execute(
            "SELECT set_config('app.escritorio_id', %s, true),"
            " set_config('app.cliente_id', %s, true)",
            (str(escritorio_id), str(cliente_id) if cliente_id else ""),
        )
        yield conexao
