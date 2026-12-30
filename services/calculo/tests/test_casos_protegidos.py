# ruff: noqa: E501
import json
from decimal import Decimal
from pathlib import Path

import pytest

from calculo import casos


def _caso(pasta: Path, nome: str, **extra: object) -> None:
    corpo = {
        "id": nome,
        "descricao": "d",
        "entrada": {},
        "esperado": {"x": "1.50"},
        "fonte": "f",
        **extra,
    }
    (pasta / f"{nome}.json").write_text(json.dumps(corpo), encoding="utf-8")


def test_casos_do_repositorio_batem_com_a_trava() -> None:
    assert casos.divergencias() == [], (
        "Os casos mudaram sem a trava: só Marcio atualiza (casos/LEIA-ME.md)"
    )


def test_casos_do_repositorio_sao_validos() -> None:
    carregados = casos.carregar_casos()
    assert len({c.id for c in carregados}) == len(carregados)


def test_trava_sem_mudanca_nao_aponta_nada(tmp_path: Path) -> None:
    _caso(tmp_path, "a")
    casos.escrever_trava(tmp_path)
    assert casos.divergencias(tmp_path) == []


def test_caso_alterado_e_apontado(tmp_path: Path) -> None:
    _caso(tmp_path, "a")
    casos.escrever_trava(tmp_path)
    _caso(tmp_path, "a", esperado={"x": "9.99"})
    assert casos.divergencias(tmp_path) == ["a.json: caso alterado"]


def test_caso_novo_e_apagado_sao_apontados(tmp_path: Path) -> None:
    _caso(tmp_path, "a")
    casos.escrever_trava(tmp_path)
    _caso(tmp_path, "b")
    (tmp_path / "a.json").unlink()
    assert casos.divergencias(tmp_path) == [
        "b.json: caso novo, fora da trava",
        "a.json: caso apagado",
    ]


def test_pasta_sem_trava_trata_todos_como_novos(tmp_path: Path) -> None:
    _caso(tmp_path, "a")
    assert casos.divergencias(tmp_path) == ["a.json: caso novo, fora da trava"]


def test_carrega_valores_como_decimal(tmp_path: Path) -> None:
    _caso(tmp_path, "a")
    (c,) = casos.carregar_casos(tmp_path)
    assert c.esperado == {"x": Decimal("1.50")}


@pytest.mark.parametrize(
    ("corpo", "mensagem"),
    [
        ('{"id": "a"}', "falta descricao, entrada, esperado, fonte"),
        ("não é json", "JSON inválido"),
    ],
)
def test_caso_mal_formado_diz_o_que_falta(tmp_path: Path, corpo: str, mensagem: str) -> None:
    (tmp_path / "a.json").write_text(corpo, encoding="utf-8")
    with pytest.raises(casos.CasoInvalido, match=mensagem):
        casos.carregar_casos(tmp_path)


def test_valor_em_float_e_recusado_para_nao_perder_centavos(tmp_path: Path) -> None:
    _caso(tmp_path, "a", esperado={"x": 1.1})
    with pytest.raises(casos.CasoInvalido, match="escreva o valor como texto"):
        casos.carregar_casos(tmp_path)


def test_id_repetido_e_recusado(tmp_path: Path) -> None:
    _caso(tmp_path, "a")
    corpo = json.loads((tmp_path / "a.json").read_text())
    (tmp_path / "b.json").write_text(json.dumps(corpo), encoding="utf-8")
    with pytest.raises(casos.CasoInvalido, match="repetido"):
        casos.carregar_casos(tmp_path)


def test_linha_de_comando_confere_e_atualiza(tmp_path: Path) -> None:
    _caso(tmp_path, "a")
    assert casos.main([], tmp_path) == 1  # caso fora da trava
    assert casos.main(["--atualizar"], tmp_path) == 0
    assert casos.main([], tmp_path) == 0
