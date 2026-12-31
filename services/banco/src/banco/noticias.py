"""Notícias da reforma guardadas sem duplicar, e o estado da última leitura da fonte."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

import psycopg


class NoticiaParaGuardar(Protocol):
    @property
    def titulo(self) -> str: ...
    @property
    def link(self) -> str: ...
    @property
    def resumo(self) -> str: ...
    @property
    def publicada_em(self) -> datetime: ...
    @property
    def assunto(self) -> str | None: ...
    @property
    def origem(self) -> str: ...


@dataclass(frozen=True)
class NoticiaGuardada:
    id: UUID
    titulo: str
    link: str
    resumo: str
    publicada_em: datetime
    assunto: str | None
    fonte: str
    vista_em: datetime


@dataclass(frozen=True)
class EstadoDaLeitura:
    ultima_tentativa: datetime | None
    ultima_leitura: datetime | None
    origem: str | None
    falha: str | None


def guardar_noticias(con: psycopg.Connection, noticias: Iterable[NoticiaParaGuardar]) -> int:
    """Guarda as notícias novas (a chave é o link) e devolve quantas são. As vistas não mudam."""
    novas = 0
    for n in noticias:
        r = con.execute(
            "INSERT INTO noticia (link, titulo, resumo, publicada_em, assunto, origem)"
            " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (link) DO NOTHING",
            (n.link, n.titulo, n.resumo, n.publicada_em, n.assunto, n.origem),
        )
        novas += r.rowcount
    return novas


def listar_noticias(con: psycopg.Connection, limite: int = 200) -> list[NoticiaGuardada]:
    """As mais recentes primeiro, pela data de publicação."""
    linhas = con.execute(
        "SELECT id, titulo, link, resumo, publicada_em, assunto, fonte, vista_em FROM noticia"
        " ORDER BY publicada_em DESC, link LIMIT %s",
        (limite,),
    ).fetchall()
    return [NoticiaGuardada(*linha) for linha in linhas]


def estado_da_leitura(con: psycopg.Connection) -> EstadoDaLeitura:
    linha = con.execute(
        "SELECT ultima_tentativa, ultima_leitura, origem, falha FROM leitura_noticias"
    ).fetchone()
    assert linha is not None
    return EstadoDaLeitura(*linha)


def reservar_leitura(con: psycopg.Connection, intervalo: timedelta) -> bool:
    """Diz se é a vez de ler a fonte: só um consegue por intervalo, em qualquer servidor."""
    r = con.execute(
        "UPDATE leitura_noticias SET ultima_tentativa = now()"
        " WHERE ultima_tentativa IS NULL OR ultima_tentativa <= now() - %s",
        (intervalo,),
    )
    return r.rowcount == 1


def registrar_leitura(con: psycopg.Connection, origem: str) -> None:
    con.execute(
        "UPDATE leitura_noticias SET ultima_leitura = now(), origem = %s, falha = NULL", (origem,)
    )


def registrar_falha(
    con: psycopg.Connection, motivo: str, intervalo: timedelta, repetir_em: timedelta
) -> None:
    """Anota a falha e libera nova tentativa em `repetir_em`, bem antes do intervalo normal."""
    con.execute(
        "UPDATE leitura_noticias SET falha = %s, ultima_tentativa = now() - %s",
        (motivo[:300], max(intervalo - repetir_em, timedelta(0))),
    )
