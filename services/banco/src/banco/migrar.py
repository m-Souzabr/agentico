from importlib import resources

import psycopg


def aplicar_migracoes(conexao: psycopg.Connection) -> list[str]:
    """Aplica em ordem as migrações ainda não aplicadas. Devolve os nomes aplicados."""
    conexao.execute(
        "CREATE TABLE IF NOT EXISTS migracao_aplicada ("
        "nome text PRIMARY KEY, aplicada_em timestamptz NOT NULL DEFAULT now())"
    )
    ja_aplicadas = {r[0] for r in conexao.execute("SELECT nome FROM migracao_aplicada")}
    arquivos = sorted(
        (a for a in resources.files("banco.migracoes").iterdir() if a.name.endswith(".sql")),
        key=lambda a: a.name,
    )
    aplicadas: list[str] = []
    for arquivo in arquivos:
        if arquivo.name in ja_aplicadas:
            continue
        conexao.execute(arquivo.read_text(encoding="utf-8"))
        conexao.execute("INSERT INTO migracao_aplicada (nome) VALUES (%s)", (arquivo.name,))
        aplicadas.append(arquivo.name)
    conexao.commit()
    return aplicadas
