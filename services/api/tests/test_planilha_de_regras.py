"""Importação da planilha de regras. Os números daqui são fictícios."""

import uuid
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path

import pytest
from banco import abrir_sessao
from banco.autenticacao import Papel
from banco.regras import RegraNaoEncontrada, regra_vigente
from django.core.management import CommandError, call_command

from api.planilha_de_regras import COLUNAS, PlanilhaInvalida, ler_planilha
from tests.conftest import Ambiente

CABECALHO = ";".join(COLUNAS)
BOA = "cbs;aliquota;1,5;percentual;01/03/2027;31/12/2027;Norma fictícia, art. 1º;Taxa de teste"
SEM_FIM = "PIS;real.aliquota;2;percentual;01/01/2020;;Norma fictícia;Outra taxa"


def _csv(*linhas: str) -> bytes:
    return ("\ufeff" + "\r\n".join((CABECALHO, *linhas)) + "\r\n").encode()


def _importar(pasta: Path, email: str, *linhas: str) -> tuple[str, str]:
    arquivo = pasta / "regras.csv"
    arquivo.write_bytes(_csv(*linhas))
    saida, erros = StringIO(), StringIO()
    call_command("importar_regras", str(arquivo), email=email, stdout=saida, stderr=erros)
    return saida.getvalue(), erros.getvalue()


def _regras(amb: Ambiente, esc: uuid.UUID) -> list[tuple[object, ...]]:
    with amb.banco() as con:
        con.execute("SET ROLE agentico_app")
        with abrir_sessao(con, esc):
            return con.execute(
                "SELECT tributo, chave, valor, vigencia_fim, revisado_por FROM regra ORDER BY tributo"
            ).fetchall()


def test_le_valor_com_virgula_data_brasileira_e_fim_em_aberto() -> None:
    a, b = ler_planilha(_csv(BOA, SEM_FIM))
    assert (a.tributo, a.valor, a.vigencia_inicio) == ("CBS", Decimal("1.5"), date(2027, 3, 1))
    assert a.vigencia_fim == date(2027, 12, 31) and b.vigencia_fim is None


@pytest.mark.parametrize(
    ("linha", "motivo"),
    [
        (BOA.replace("1,5", "1.650"), "vírgula"),
        (BOA.replace("1,5", ""), "falta preencher valor"),
        (BOA.replace("percentual", "%"), "unidade"),
        (BOA.replace("01/03/2027", "2027-03-01"), "dia/mês/ano"),
        (BOA.replace("31/12/2027", "01/01/2027"), "antes do início"),
        (BOA.replace("Norma fictícia, art. 1º", ""), "falta preencher norma"),
        (BOA + ";sobra", "colunas"),
        ("cbs;aliquota", "colunas"),
    ],
)
def test_linha_errada_diz_onde_e_por_que(linha: str, motivo: str) -> None:
    with pytest.raises(PlanilhaInvalida, match=f"linha 3: .*{motivo}"):
        ler_planilha(_csv(SEM_FIM, linha))


def test_recusa_repetida_vazia_cabecalho_e_codificacao() -> None:
    for conteudo, motivo in (
        (_csv(BOA, BOA), "repetida"),
        (_csv(), "nenhuma regra"),
        (b"a;b\n1;2\n", "primeira linha"),
        (_csv(BOA).decode().encode("latin-1", "ignore"), "UTF-8"),
    ):
        with pytest.raises(PlanilhaInvalida, match=motivo):
            ler_planilha(conteudo)


def test_entra_sem_revisao_so_no_escritorio_do_acesso(amb: Ambiente, tmp_path: Path) -> None:
    ea, eb = amb.escritorio("A"), amb.escritorio("B")
    amb.usuario(ea, "a@x.com", Papel.CONTADOR_RESPONSAVEL)
    amb.usuario(eb, "b@x.com", Papel.CONTADOR_RESPONSAVEL)
    saida, _ = _importar(tmp_path, "A@x.com", BOA, SEM_FIM)
    assert "2 cadastrada(s)" in saida
    regras = _regras(amb, ea)
    assert [r[0] for r in regras] == ["CBS", "PIS"] and all(r[4] is None for r in regras)
    assert _regras(amb, eb) == []
    with amb.banco() as con, pytest.raises(RegraNaoEncontrada):
        regra_vigente(con, ea, "CBS", "aliquota", date(2027, 3, 1))


def test_repetir_nao_duplica_nem_altera(amb: Ambiente, tmp_path: Path) -> None:
    esc = amb.escritorio("A")
    amb.usuario(esc, "a@x.com", Papel.CONTADOR_RESPONSAVEL)
    _importar(tmp_path, "a@x.com", BOA)
    assert "0 cadastrada(s), 1 já existia(m)" in _importar(tmp_path, "a@x.com", BOA)[0]
    _, erros = _importar(tmp_path, "a@x.com", BOA.replace("1,5", "9"))
    assert "outro conteúdo" in erros
    assert [r[2] for r in _regras(amb, esc)] == [Decimal("1.5")]


def test_um_erro_na_planilha_nao_grava_nada(amb: Ambiente, tmp_path: Path) -> None:
    esc = amb.escritorio("A")
    amb.usuario(esc, "a@x.com", Papel.CONTADOR_RESPONSAVEL)
    with pytest.raises(CommandError, match="Nada foi cadastrado"):
        _importar(tmp_path, "a@x.com", BOA, SEM_FIM.replace("2;", "dois;"))
    with pytest.raises(CommandError, match="Não há acesso"):
        _importar(tmp_path, "outro@x.com", BOA)
    assert _regras(amb, esc) == []


def test_pela_pagina_so_o_painel_cadastra_e_um_erro_nao_grava_nada(amb: Ambiente) -> None:
    esc = amb.escritorio("A")
    amb.usuario(esc, "c@x.com", Papel.CONTADOR_RESPONSAVEL)
    amb.usuario(esc, "u@x.com")

    def enviar(email: str, *linhas: str) -> tuple[int, dict[str, object]]:
        arquivo = {"arquivo": ("regras.csv", _csv(*linhas))}
        r = amb.http.post("/regras/importacao", headers=amb.entrar(email), files=arquivo)
        return r.status_code, r.json()

    assert enviar("u@x.com", BOA)[0] == 403
    status, corpo = enviar("c@x.com", BOA, SEM_FIM.replace("2;", "dois;"))
    assert status == 422 and "linha 3" in str(corpo["detail"])
    assert _regras(amb, esc) == []
    status, corpo = enviar("c@x.com", BOA)
    assert status == 200 and len(corpo["cadastradas"]) == 1  # type: ignore[arg-type]
    assert [r[4] for r in _regras(amb, esc)] == [None]
