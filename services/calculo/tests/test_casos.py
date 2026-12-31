# ruff: noqa: E501
import json
from decimal import Decimal
from pathlib import Path

import pytest

from calculo import casos


def _caso(pasta: Path, nome: str, **extra: object) -> None:
    corpo = {
        "id": nome, "descricao": "d", "entrada": {}, "esperado": {"x": "1.50"}, "fonte": "f", **extra
    }  # fmt: skip
    (pasta / f"{nome}.json").write_text(json.dumps(corpo), encoding="utf-8")


def test_casos_do_repositorio_sao_validos() -> None:
    carregados = casos.carregar_casos()
    assert len({c.id for c in carregados}) == len(carregados)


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
