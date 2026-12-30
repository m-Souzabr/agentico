from importlib import resources
from importlib.resources.abc import Traversable

import psycopg


def aplicar_migracoes(
    conexao: psycopg.Connection,
    ate: str | None = None,
    diretorio: Traversable | None = None,
) -> list[str]:
    """Aplica em ordem as migrações ainda não aplicadas. Devolve os nomes aplicados.

    Cada migração roda na sua própria transação: se uma falha, nada dela fica no banco e as
    anteriores continuam aplicadas. `ate` (prefixo do nome) para na migração indicada.
    """
    conexao.execute(
        "CREATE TABLE IF NOT EXISTS migracao_aplicada ("
        "nome text PRIMARY KEY, aplicada_em timestamptz NOT NULL DEFAULT now())"
    )
    conexao.commit()
    ja_aplicadas = {r[0] for r in conexao.execute("SELECT nome FROM migracao_aplicada")}
    pasta = diretorio if diretorio is not None else resources.files("banco.migracoes")
    arquivos = sorted((a for a in pasta.iterdir() if a.name.endswith(".sql")), key=lambda a: a.name)
    aplicadas: list[str] = []
    for arquivo in arquivos:
        if arquivo.name in ja_aplicadas:
            continue
        try:
            with conexao.transaction():
                conexao.execute(arquivo.read_text(encoding="utf-8"))
                conexao.execute("INSERT INTO migracao_aplicada (nome) VALUES (%s)", (arquivo.name,))
        except psycopg.Error:
            conexao.rollback()
            raise
        conexao.commit()  # fixa esta migração antes de tentar a próxima
        aplicadas.append(arquivo.name)
        if ate is not None and arquivo.name.startswith(ate):
            break
    conexao.commit()
    return aplicadas
