import io
from typing import Any

import httpx
from openpyxl import Workbook

from tests.conftest import Ambiente

CNPJ = "11.222.333/0001-81"


def _xlsx(linhas: list[Any]) -> bytes:
    pasta = Workbook()
    for linha in linhas:
        pasta.active.append(linha)  # type: ignore[union-attr]
    saida = io.BytesIO()
    pasta.save(saida)
    return saida.getvalue()


def _balancete(cnpj: str = CNPJ, periodo: str = "01/03/2027 a 31/03/2027", credito: int = 1500) -> bytes:
    return _xlsx([
        ["Empresa: Cli Ltda"], [f"CNPJ: {cnpj}"], [f"Período: {periodo}"],
        ["Código", "Descrição", "Débito", "Crédito"],
        ["1.1", "Caixa", 1500, 0], ["2.1", "Fornecedores", 0, credito],
    ])  # fmt: skip


def _pronto(amb: Ambiente) -> tuple[dict[str, str], str]:
    esc = amb.escritorio("A")
    amb.usuario(esc, "ana@x.com")
    h = amb.entrar("ana@x.com")
    cid = str(amb.http.post("/clientes", headers=h, json={"nome": "Cli", "cnpj": CNPJ}).json()["id"])
    return h, cid


def _enviar(
    amb: Ambiente, h: dict[str, str], cid: str, tipo: str, nome: str, dados: bytes, mes: str = "2027-03"
) -> httpx.Response:
    return amb.http.post(
        f"/clientes/{cid}/dominio", headers=h, data={"tipo": tipo, "competencia": mes},
        files={"arquivo": (nome, dados, "application/octet-stream")},
    )  # fmt: skip


def test_situacao_comeca_faltando_e_vira_lido_depois_do_envio(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    antes = amb.http.get(f"/clientes/{cid}/dominio?competencia=2027-03", headers=h).json()
    assert [r["lido"] for r in antes["relatorios"]] == [False, False, False] and antes[
        "ultima_importacao"
    ] is None
    r = _enviar(amb, h, cid, "balancete", "bal.xlsx", _balancete())
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["lido"] is True and all(c["ok"] for c in corpo["conferencias"])
    assert {c["id"] for c in corpo["conferencias"]} == {"empresa", "periodo", "partidas", "linhas"}
    depois = amb.http.get(f"/clientes/{cid}/dominio?competencia=2027-03", headers=h).json()
    bal = depois["relatorios"][0]
    assert bal["lido"] and bal["arquivo"] == "bal.xlsx" and depois["ultima_importacao"] == bal["importado_em"]
    outro_mes = amb.http.get(f"/clientes/{cid}/dominio?competencia=2027-04", headers=h).json()
    assert outro_mes["relatorios"][0]["lido"] is False and outro_mes["ultima_importacao"] is not None
    assert amb.http.get(f"/clientes/{cid}", headers=h).json()["tem_balancete"] is True


def test_conferencia_recusa_outra_empresa_outro_periodo_e_partidas_desiguais(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    casos = {
        "empresa": _balancete(cnpj="45.723.174/0001-10"),
        "periodo": _balancete(periodo="01/04/2027 a 30/04/2027"),
        "partidas": _balancete(credito=1400),
    }
    for falha, dados in casos.items():
        corpo = _enviar(amb, h, cid, "balancete", f"{falha}.xlsx", dados).json()
        assert corpo["lido"] is False and "não foi guardado" in corpo["motivo"]
        assert [c["id"] for c in corpo["conferencias"] if not c["ok"]] == [falha]
    assert amb.http.get(f"/clientes/{cid}/documentos", headers=h).json() == []


def test_erros_por_linha_e_arquivo_ilegivel(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    sujo = _xlsx([
        [f"CNPJ: {CNPJ}"], ["Período: 01/03/2027 a 31/03/2027"],
        ["Código", "Descrição", "Débito", "Crédito"],
        ["1.1", "Caixa", "x", 0], ["2.1", "Fornecedores", 0, 0],
    ])  # fmt: skip
    corpo = _enviar(amb, h, cid, "balancete", "sujo.xlsx", sujo).json()
    assert (
        corpo["lido"] is False
        and corpo["erros"][0]["linha"] == 4
        and "inválido" in corpo["erros"][0]["motivo"]
    )
    pdf = _enviar(amb, h, cid, "balancete", "bal.pdf", b"%PDF-1.4").json()
    assert pdf["lido"] is False and "PDF" in pdf["motivo"] and pdf["conferencias"] == []


def test_plano_de_contas_nao_pede_periodo_e_reenvio_nao_duplica(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    plano = f"CNPJ: {CNPJ}\nCódigo;Nome\n1;Ativo\n1.1;Caixa\n".encode()
    corpo = _enviar(amb, h, cid, "plano", "plano.txt", plano).json()
    assert corpo["lido"] is True and {c["id"] for c in corpo["conferencias"]} == {"empresa", "linhas"}
    _enviar(amb, h, cid, "plano", "plano.txt", plano)
    assert len(amb.http.get(f"/clientes/{cid}/documentos", headers=h).json()[0]["documentos"]) == 1


def test_entradas_invalidas_e_isolamento_entre_escritorios(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    assert (
        amb.http.post(
            f"/clientes/{cid}/dominio",
            headers=h,
            data={"tipo": "balancete", "competencia": "2027-03"},
            files={"outro": ("o.txt", b"x")},
        ).status_code
        == 422
    )
    assert _enviar(amb, h, cid, "xml", "a.xlsx", b"x").status_code == 422
    assert _enviar(amb, h, cid, "balancete", "a.xlsx", b"x", mes="março").status_code == 422
    assert amb.http.get(f"/clientes/{cid}/dominio?competencia=xx", headers=h).status_code == 422
    esc2 = amb.escritorio("B")
    amb.usuario(esc2, "bia@x.com")
    h2 = amb.entrar("bia@x.com")
    assert amb.http.get(f"/clientes/{cid}/dominio?competencia=2027-03", headers=h2).status_code == 404
    assert _enviar(amb, h2, cid, "balancete", "a.xlsx", _balancete()).status_code == 404
    assert amb.http.get(f"/clientes/{cid}/dominio?competencia=2027-03").status_code == 401
