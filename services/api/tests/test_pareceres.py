from datetime import date
from uuid import UUID

from tests.conftest import Ambiente, parecer

CNPJ = "11.222.333/0001-81"
MD = "# Simulação\n\n## Conclusão\nFora do DAS sobra mais.\n"


def _cliente(amb: Ambiente, h: dict[str, str], nome: str = "Serra Fina", cnpj: str = CNPJ) -> str:
    return str(
        amb.http.post("/clientes", headers=h, json={"nome": nome, "cnpj": cnpj}).json()["id"]
    )


def _preparar(amb: Ambiente):  # type: ignore[no-untyped-def]
    esc = amb.escritorio("A")
    amb.usuario(esc, "ana@x.com")
    return esc, amb.entrar("ana@x.com")


def test_pareceres_exigem_login(amb: Ambiente) -> None:
    for caminho in ("/pareceres", "/pareceres/00000000-0000-0000-0000-000000000000"):
        assert amb.http.get(caminho).status_code == 401


def test_lista_busca_e_vencimento(amb: Ambiente) -> None:
    amb.config.hoje = lambda: date(2027, 9, 2)
    esc, h = _preparar(amb)
    cid = _cliente(amb, h)
    parecer(amb, esc, UUID(cid), "Simulação IBS", MD, validade="2027-09-01")
    parecer(amb, esc, UUID(cid), "Plano de ação", MD, estado="revisar")
    lista = amb.http.get("/pareceres", headers=h).json()
    assert [(p["titulo"], p["estado"], p["vencido"]) for p in lista] == [
        ("Plano de ação", "revisar", False),
        ("Simulação IBS", "aprovado", True),
    ]
    assert lista[0]["cliente_nome"] == "Serra Fina"
    assert [p["titulo"] for p in amb.http.get("/pareceres?busca=simula", headers=h).json()] == [
        "Simulação IBS"
    ]
    assert [p["titulo"] for p in amb.http.get("/pareceres?busca=serra", headers=h).json()] == [
        "Plano de ação", "Simulação IBS",
    ]  # fmt: skip


def test_detalhe_e_download_do_md(amb: Ambiente) -> None:
    esc, h = _preparar(amb)
    uid = UUID(_cliente(amb, h))
    pid = parecer(amb, esc, uid, "Simulação IBS", MD)
    d = amb.http.get(f"/pareceres/{pid}", headers=h).json()
    assert (
        d["conteudo_md"] == MD and d["fontes"] == ["balancete.pdf"] and d["aprovador"] == "Marcia"
    )
    assert (
        d["regras"][0]["tributo"] == "CBS"
        and "@" in d["regras"][0]["versao"]
        and d["versoes"][0]["estado"] == "aprovado"
    )
    arq = amb.http.get(f"/pareceres/{pid}/arquivo", headers=h)
    assert (
        arq.status_code == 200
        and arq.text.startswith("---\n")
        and "Fora do DAS sobra mais." in arq.text
    )
    assert arq.headers["content-disposition"].startswith("attachment")
    assert arq.headers["x-content-type-options"] == "nosniff"


def test_parecer_de_outro_escritorio_da_404_e_nao_lista(amb: Ambiente) -> None:
    ea, hA = _preparar(amb)
    eb = amb.escritorio("B")
    amb.usuario(eb, "b@x.com")
    hB = amb.entrar("b@x.com")
    pid = parecer(amb, ea, UUID(_cliente(amb, hA)), "Segredo", MD)
    assert amb.http.get("/pareceres", headers=hB).json() == []
    assert amb.http.get(f"/pareceres/{pid}", headers=hB).status_code == 404
    assert amb.http.get(f"/pareceres/{pid}/arquivo", headers=hB).status_code == 404
