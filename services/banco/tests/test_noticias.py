from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from banco.noticias import (
    estado_da_leitura,
    guardar_noticias,
    listar_noticias,
    registrar_falha,
    registrar_leitura,
    reservar_leitura,
)


@dataclass
class N:
    titulo: str
    link: str
    publicada_em: datetime
    resumo: str = "Resumo"
    assunto: str | None = "RTC"
    origem: str = "rss"


def _n(i: int, dia: int | None = None) -> N:
    return N(
        f"Notícia {i}",
        f"https://www.gov.br/receitafederal/n{i}",
        datetime(2026, 12, dia or i, 12, tzinfo=UTC),
    )


def test_guarda_sem_duplicar_e_lista_da_mais_recente_para_a_mais_antiga(
    conexao: psycopg.Connection,
) -> None:
    assert guardar_noticias(conexao, [_n(1), _n(3), _n(2)]) == 3
    assert guardar_noticias(conexao, [_n(3), _n(4)]) == 1  # a 3 já estava
    assert [n.titulo for n in listar_noticias(conexao)] == [
        "Notícia 4",
        "Notícia 3",
        "Notícia 2",
        "Notícia 1",
    ]
    assert listar_noticias(conexao)[0].fonte == "Receita Federal"


def test_notícia_já_guardada_mantém_o_texto_original(conexao: psycopg.Connection) -> None:
    guardar_noticias(conexao, [_n(1)])
    alterada = N("Título reescrito", _n(1).link, _n(1).publicada_em, resumo="Outro")
    assert guardar_noticias(conexao, [alterada]) == 0
    (n,) = listar_noticias(conexao)
    assert (n.titulo, n.resumo) == ("Notícia 1", "Resumo")


def test_o_banco_nao_deixa_alterar_nem_apagar(conexao: psycopg.Connection) -> None:
    guardar_noticias(conexao, [_n(1)])
    conexao.commit()
    for comando in ("UPDATE noticia SET titulo = 'x'", "DELETE FROM noticia"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # o app nem tem a permissão
            conexao.execute(comando)
        conexao.rollback()
    for comando in ("UPDATE noticia SET titulo = 'x'", "DELETE FROM noticia"):
        conexao.execute(
            "RESET ROLE"
        )  # nem o dono altera: o gatilho segura (o rollback desfaz o RESET)
        with pytest.raises(psycopg.errors.IntegrityConstraintViolation):
            conexao.execute(comando)
        conexao.rollback()


def test_o_banco_recusa_link_de_fora_do_gov_br(conexao: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        guardar_noticias(
            conexao, [N("x", "https://golpe.example/x", datetime(2026, 12, 1, tzinfo=UTC))]
        )


def test_so_uma_leitura_por_intervalo(conexao: psycopg.Connection) -> None:
    meia_hora = timedelta(minutes=30)
    assert estado_da_leitura(conexao).ultima_tentativa is None
    assert reservar_leitura(conexao, meia_hora) is True
    conexao.commit()
    assert (
        reservar_leitura(conexao, meia_hora) is False
    )  # outro pedido logo em seguida não lê de novo
    assert reservar_leitura(conexao, timedelta(0)) is True  # com intervalo zero, sempre pode


def test_registra_leitura_e_falha(conexao: psycopg.Connection) -> None:
    registrar_falha(conexao, "Tempo esgotado", timedelta(minutes=30), timedelta(minutes=5))
    e = estado_da_leitura(conexao)
    assert e.falha == "Tempo esgotado" and e.ultima_leitura is None
    assert reservar_leitura(conexao, timedelta(minutes=30)) is False  # ainda é cedo
    assert (
        reservar_leitura(conexao, timedelta(minutes=4)) is True
    )  # mas a falha libera nova tentativa em ~5 min
    registrar_leitura(conexao, "listagem")
    e = estado_da_leitura(conexao)
    assert e.falha is None and e.origem == "listagem" and e.ultima_leitura is not None
