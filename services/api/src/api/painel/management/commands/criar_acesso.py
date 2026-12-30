import os
import uuid
from getpass import getpass
from typing import Any

from banco import abrir_sessao
from banco.autenticacao import Papel, cadastrar_usuario
from django.core.management.base import BaseCommand, CommandError, CommandParser

from api.configuracao import configuracao


class Command(BaseCommand):
    help = "Cria um escritório com o primeiro acesso. A senha vem de AGENTICO_SENHA ou é pedida na hora."
    requires_system_checks: list[str] = []

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--escritorio", required=True)
        parser.add_argument("--email", required=True)
        parser.add_argument("--nome", required=True)
        papeis = [p.value for p in Papel]
        parser.add_argument("--papel", choices=papeis, default=Papel.CONTADOR_RESPONSAVEL.value)

        parser.add_argument("--se-vazio", action="store_true", help="Não faz nada se já houver algum acesso")

    def handle(self, *args: Any, **opcoes: Any) -> None:
        if opcoes["se_vazio"]:
            with configuracao().conectar() as con:
                if con.execute("SELECT 1 FROM credencial LIMIT 1").fetchone():
                    return
        senha = os.environ.get("AGENTICO_SENHA") or getpass("Senha: ")
        escritorio = uuid.uuid4()
        with configuracao().conectar() as con:
            with abrir_sessao(con, escritorio):
                con.execute(
                    "INSERT INTO escritorio (id, nome) VALUES (%s, %s)", (escritorio, opcoes["escritorio"])
                )
                try:
                    cadastrar_usuario(
                        con, escritorio, opcoes["email"], opcoes["nome"], Papel(opcoes["papel"]), senha
                    )
                except ValueError as erro:
                    raise CommandError(str(erro)) from None
        self.stdout.write(f"Acesso criado para {opcoes['email']}")
