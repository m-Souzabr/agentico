from typing import Any

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Desativado: o esquema vem de services/banco/src/banco/migracoes."
    requires_system_checks: list[str] = []

    def handle(self, *args: Any, **opcoes: Any) -> None:
        raise CommandError("Crie um arquivo SQL em services/banco/src/banco/migracoes")
