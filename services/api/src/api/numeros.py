"""Os números do mês a partir de um arquivo enviado na página do cliente."""

from uuid import UUID

import psycopg
from banco.autenticacao import Usuario
from banco.importacoes import ImportacaoInvalida, ler_na_pagina_do_cliente
from leitores import ArquivoInvalido

from api.importar_clientes import ler_arquivo

LIDOS = ("balancete", "pgdas", "faturamento")


def atualizar_numeros(  # noqa: PLR0913
    con: psycopg.Connection, u: Usuario, cliente_id: UUID, documento_id: UUID, nome: str,
    conteudo: bytes, tipo: str,
) -> str | None:  # fmt: skip
    """Lê receita, compras e folha. O arquivo já está guardado: se a leitura falha, volta o aviso."""
    if tipo not in LIDOS:
        return None
    try:
        lido = ler_arquivo(nome, conteudo)
        if lido.tipo != tipo:
            raise ArquivoInvalido("O conteúdo não é do tipo escolhido.")
        ler_na_pagina_do_cliente(con, u, cliente_id, documento_id, lido)
        con.commit()
    except (ArquivoInvalido, ImportacaoInvalida) as erro:
        con.rollback()
        return f"O arquivo foi guardado, mas os números dele não entraram na análise. {erro}"
    return None
