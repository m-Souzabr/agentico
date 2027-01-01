import logging
from typing import Any

from banco import abrir_sessao
from banco.noticias import estado_da_leitura
from django.core.management.base import BaseCommand, CommandError

from api.configuracao import configuracao
from api.monitoramento import ler_fontes, monitorar

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Lê a fonte oficial e abre as tarefas de cada escritório. Para rodar todo dia, agendado."
    requires_system_checks: list[str] = []

    def handle(self, *args: Any, **opcoes: Any) -> None:
        config = configuracao()
        falhas = 0
        with config.conectar() as con:
            # A lista de escritórios só o dono do banco vê; o trabalho roda com o papel do app.
            escritorios = [r[0] for r in con.execute("SELECT DISTINCT escritorio_id FROM credencial")]
            con.execute("SET ROLE agentico_app")
            con.commit()
            ler_fontes(con, config.buscar_noticias)
            for escritorio_id in escritorios:
                try:
                    with abrir_sessao(con, escritorio_id):
                        da_lei, abertas, resolvidas = monitorar(con, escritorio_id, config.hoje())
                    con.commit()
                except Exception:
                    log.exception("Falha ao monitorar o escritório %s", escritorio_id)
                    con.rollback()
                    falhas += 1
                    continue
                self.stdout.write(
                    f"{escritorio_id}: {da_lei} da legislação, {abertas} pendências abertas,"
                    f" {resolvidas} resolvidas"
                )
            falha = estado_da_leitura(con).falha
        if falha:
            self.stderr.write(f"A fonte não respondeu: {falha}")
        if falhas:
            raise CommandError(f"{falhas} escritório(s) com falha")
