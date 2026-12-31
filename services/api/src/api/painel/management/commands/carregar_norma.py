from datetime import date
from pathlib import Path
from typing import Any

import psycopg
from banco.normas import cadastrar_dispositivo, cadastrar_norma, normalizar_referencia
from django.core.management.base import BaseCommand, CommandError, CommandParser
from leitores import ArquivoInvalido, Lei, ler_lei

from api.configuracao import configuracao


class Command(BaseCommand):
    help = (
        "Carrega uma norma a partir da página oficial salva em arquivo. Sem --gravar, só mostra o que leu."
    )
    requires_system_checks: list[str] = []

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("arquivo", type=Path, help="Página salva do Planalto (HTML)")
        parser.add_argument("--tipo", required=True, help="LC, LEI, EC, DEC, IN...")
        parser.add_argument("--numero", required=True)
        parser.add_argument("--ano", required=True, type=int)
        parser.add_argument("--ementa", required=True)
        parser.add_argument("--fonte-url", required=True, help="Endereço oficial, com https")
        parser.add_argument("--vigencia-inicio", required=True, type=date.fromisoformat)
        parser.add_argument("--gravar", action="store_true", help="Grava depois de conferido o texto")

    def handle(self, *args: Any, **o: Any) -> None:
        if not o["fonte_url"].startswith("https://"):
            raise CommandError("A fonte precisa ser um endereço https")
        try:
            lei = ler_lei(o["arquivo"].read_bytes())
        except (OSError, ArquivoInvalido) as erro:
            raise CommandError(f"Não consegui ler a norma: {erro}") from None
        for aviso in lei.avisos:
            self.stderr.write(f"aviso: {aviso}")
        primeiro, ultimo = lei.dispositivos[0], lei.dispositivos[-1]
        self.stdout.write(
            f"{len(lei.dispositivos)} dispositivos, de {primeiro.referencia} a {ultimo.referencia}"
        )
        if not o["gravar"]:
            for d in (primeiro, ultimo):
                self.stdout.write(f"\n{d.referencia}: {d.texto[:300]}")
            self.stdout.write("\nNada foi gravado. Confira com a fonte oficial e repita com --gravar.")
            return
        with configuracao().conectar() as con:
            novos, diferentes = _gravar(con, lei, o)
        for referencia in diferentes:
            self.stderr.write(f"não mexi, já existe com outro texto: {referencia}")
        self.stdout.write(f"{novos} gravado(s), {len(diferentes)} diferente(s) do que está na base.")


def _gravar(con: psycopg.Connection, lei: Lei, o: dict[str, Any]) -> tuple[int, list[str]]:
    achada = con.execute(
        "SELECT id FROM norma WHERE tipo = %s AND numero = %s AND ano = %s",
        (o["tipo"].upper().strip(), o["numero"].replace(".", ""), o["ano"]),
    ).fetchone()
    norma_id = (
        achada[0]
        if achada
        else cadastrar_norma(
            con, tipo=o["tipo"], numero=o["numero"], ano=o["ano"], ementa=o["ementa"],
            fonte_url=o["fonte_url"], vigencia_inicio=o["vigencia_inicio"],
        )
    )  # fmt: skip
    na_base: dict[str, str] = dict(
        con.execute(
            "SELECT referencia_norm, texto FROM dispositivo WHERE norma_id = %s", (norma_id,)
        ).fetchall()
    )
    novos, diferentes = 0, []
    for d in lei.dispositivos:
        chave = normalizar_referencia(d.referencia)
        if chave in na_base:
            if na_base[chave] != d.texto:
                diferentes.append(d.referencia)
            continue
        cadastrar_dispositivo(
            con, norma_id, referencia=d.referencia, texto=d.texto, fonte_url=o["fonte_url"],
            vigencia_inicio=o["vigencia_inicio"],
        )  # fmt: skip
        novos += 1
    return novos, diferentes
