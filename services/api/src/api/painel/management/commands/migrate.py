from typing import Any

from banco import aplicar_migracoes
from django.core.management.base import BaseCommand

from api.configuracao import configuracao


class Command(BaseCommand):
    help = "Aplica as migrações SQL de services/banco, única origem do esquema."
    requires_system_checks: list[str] = []

    def handle(self, *args: Any, **opcoes: Any) -> None:
        with configuracao().conectar() as con:
            aplicadas = aplicar_migracoes(con)
        self.stdout.write("Migrações aplicadas: " + (", ".join(aplicadas) or "nenhuma pendente"))
