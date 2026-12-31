from pathlib import Path
from typing import Any

import psycopg
from banco import abrir_sessao
from banco.autenticacao import Papel, Usuario
from django.core.management.base import BaseCommand, CommandError, CommandParser

from api.configuracao import configuracao
from api.planilha_de_regras import PlanilhaInvalida, importar_regras, ler_planilha


def _usuario(con: psycopg.Connection, email: str) -> Usuario:
    achado = con.execute(
        "SELECT usuario_id, escritorio_id FROM credencial WHERE lower(email) = lower(%s)", (email.strip(),)
    ).fetchone()
    if achado is None:
        raise CommandError(f"Não há acesso com o e-mail {email}")
    with abrir_sessao(con, achado[1]):
        linha = con.execute("SELECT nome, papel FROM usuario WHERE id = %s", (achado[0],)).fetchone()
    assert linha is not None
    return Usuario(achado[0], achado[1], email, linha[0], Papel(linha[1]))


class Command(BaseCommand):
    help = "Cadastra regras fiscais de uma planilha CSV, sem revisão. O contador revisa em /admin."
    requires_system_checks: list[str] = []

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("planilha", type=Path)
        parser.add_argument("--email", required=True, help="Acesso do escritório que recebe as regras")

    def handle(self, *args: Any, **opcoes: Any) -> None:
        try:
            linhas = ler_planilha(Path(opcoes["planilha"]).read_bytes())
        except OSError as erro:
            raise CommandError(f"Não consegui ler a planilha: {erro}") from None
        except PlanilhaInvalida as erro:
            raise CommandError(f"Nada foi cadastrado.\n{erro}") from None
        with configuracao().conectar() as con:
            resultado = importar_regras(con, _usuario(con, opcoes["email"]), linhas)
        for linha in resultado.cadastradas:
            self.stdout.write(f"cadastrada, falta revisar: {linha}")
        for linha in resultado.diferentes:
            self.stderr.write(f"não mexi, já existe com outro conteúdo: {linha}")
        self.stdout.write(
            f"{len(resultado.cadastradas)} cadastrada(s), {len(resultado.ja_existiam)} já existia(m),"
            f" {len(resultado.diferentes)} diferente(s) do que está no banco."
        )
        self.stdout.write("O app só usa uma regra depois que o contador responsável a revisa em /admin.")
