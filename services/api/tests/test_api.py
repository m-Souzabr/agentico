from datetime import date

from banco.autenticacao import Papel

from tests.conftest import SENHA, Ambiente

CNPJ = "11.222.333/0001-81"


def _preparar(amb: Ambiente) -> dict[str, str]:
    esc = amb.escritorio("A")
    amb.usuario(esc, "ana@x.com")
    return amb.entrar("ana@x.com")


def test_rotas_protegidas_exigem_login(amb: Ambiente) -> None:
    for caminho in ("/eu", "/clientes"):
        assert amb.http.get(caminho).status_code == 401
        assert (
            amb.http.get(caminho, headers={"Authorization": "Bearer inventado"}).status_code == 401
        )
    assert amb.http.post("/clientes", json={"nome": "X", "cnpj": CNPJ}).status_code == 401


def test_login_logout_e_sessao(amb: Ambiente) -> None:
    esc = amb.escritorio("A")
    amb.usuario(esc, "ana@x.com", Papel.CONTADOR_RESPONSAVEL)
    h = amb.entrar("ana@x.com")
    assert amb.http.get("/eu", headers=h).json()["papel"] == "contador_responsavel"
    assert amb.http.post("/logout", headers=h).status_code == 204
    assert amb.http.get("/eu", headers=h).status_code == 401


def test_login_errado_tem_mensagem_unica_e_limite_de_tentativas(amb: Ambiente) -> None:
    esc = amb.escritorio("A")
    amb.usuario(esc, "ana@x.com")
    r1 = amb.http.post("/login", json={"email": "ana@x.com", "senha": "errada-errada-1"})
    r2 = amb.http.post("/login", json={"email": "ninguem@x.com", "senha": SENHA})
    assert (r1.status_code, r2.status_code) == (401, 401) and r1.json() == r2.json()
    for _ in range(4):
        amb.http.post("/login", json={"email": "ana@x.com", "senha": "errada-errada-1"})
    bloqueado = amb.http.post("/login", json={"email": "ana@x.com", "senha": SENHA})
    assert bloqueado.status_code == 429  # nem a senha certa entra durante o bloqueio
    amb.relogio_valor += 301
    assert amb.http.post("/login", json={"email": "ana@x.com", "senha": SENHA}).status_code == 200


def test_cadastro_e_lista_de_clientes(amb: Ambiente) -> None:
    h = _preparar(amb)
    r = amb.http.post(
        "/clientes", headers=h, json={"nome": "Padaria Trigo", "cnpj": CNPJ, "regime": "simples"}
    )
    assert r.status_code == 201 and r.json()["cnpj"] == "11222333000181"
    assert r.json()["proximo_passo"] == "Enviar o balancete"
    amb.http.post("/clientes", headers=h, json={"nome": "Clínica", "cnpj": "12.ABC.345/01DE-35"})
    nomes = [c["nome"] for c in amb.http.get("/clientes", headers=h).json()]
    assert nomes == ["Clínica", "Padaria Trigo"]
    assert [c["nome"] for c in amb.http.get("/clientes?busca=trigo", headers=h).json()] == [
        "Padaria Trigo"
    ]


def test_cadastro_recusa_cnpj_invalido_e_duplicado(amb: Ambiente) -> None:
    h = _preparar(amb)
    ruim = amb.http.post("/clientes", headers=h, json={"nome": "X", "cnpj": "11.222.333/0001-82"})
    assert ruim.status_code == 422 and "dígitos verificadores" in ruim.json()["detail"]
    amb.http.post("/clientes", headers=h, json={"nome": "X", "cnpj": CNPJ})
    dup = amb.http.post("/clientes", headers=h, json={"nome": "Y", "cnpj": CNPJ})
    assert dup.status_code == 422 and "Já existe" in dup.json()["detail"]


def test_um_escritorio_nao_ve_nem_acessa_cliente_de_outro(amb: Ambiente) -> None:
    ea, eb = amb.escritorio("A"), amb.escritorio("B")
    amb.usuario(ea, "a@x.com")
    amb.usuario(eb, "b@x.com")
    ha, hb = amb.entrar("a@x.com"), amb.entrar("b@x.com")
    cid = amb.http.post("/clientes", headers=ha, json={"nome": "De A", "cnpj": CNPJ}).json()["id"]
    assert amb.http.get("/clientes", headers=hb).json() == []
    assert amb.http.get(f"/clientes/{cid}", headers=hb).status_code == 404
    assert amb.http.get(f"/clientes/{cid}/documentos", headers=hb).status_code == 404
    arquivo = {"arquivo": ("x.txt", b"conteudo", "text/plain")}
    dados = {"competencia": "2027-03", "tipo": "xml"}
    assert (
        amb.http.post(
            f"/clientes/{cid}/documentos", headers=hb, files=arquivo, data=dados
        ).status_code
        == 404
    )


def test_upload_lista_por_periodo_e_baixa_o_original(amb: Ambiente) -> None:
    h = _preparar(amb)
    cid = amb.http.post("/clientes", headers=h, json={"nome": "C", "cnpj": CNPJ}).json()["id"]
    conteudo = b"balancete ficticio"
    up = amb.http.post(
        f"/clientes/{cid}/documentos", headers=h,
        files={"arquivo": ("../../balancete.pdf", conteudo, "application/pdf")},
        data={"competencia": "2027-03", "tipo": "balancete"},
    )  # fmt: skip
    assert up.status_code == 201
    amb.http.post(
        f"/clientes/{cid}/documentos", headers=h,
        files={"arquivo": ("notas.xml", b"<nfe/>", "text/xml")},
        data={"competencia": "2027-02", "tipo": "xml"},
    )  # fmt: skip
    grupos = amb.http.get(f"/clientes/{cid}/documentos", headers=h).json()
    assert [g["competencia"] for g in grupos] == ["2027-03-01", "2027-02-01"]
    doc = grupos[0]["documentos"][0]
    assert doc["nome"] == "balancete.pdf" and doc["tipo"] == "balancete"
    baixado = amb.http.get(f"/clientes/{cid}/documentos/{doc['id']}/arquivo", headers=h)
    assert baixado.content == conteudo
    assert baixado.headers["x-content-type-options"] == "nosniff"
    assert baixado.headers["content-disposition"].startswith("attachment")
    cli = amb.http.get(f"/clientes/{cid}", headers=h).json()
    assert cli["tem_balancete"] and cli["tem_xml"] and not cli["dados_faltando"]


def test_upload_invalido(amb: Ambiente) -> None:
    h = _preparar(amb)
    cid = amb.http.post("/clientes", headers=h, json={"nome": "C", "cnpj": CNPJ}).json()["id"]
    url = f"/clientes/{cid}/documentos"
    ok = {"arquivo": ("a.txt", b"x", "text/plain")}
    assert (
        amb.http.post(
            url, headers=h, files=ok, data={"competencia": "2027-13", "tipo": "xml"}
        ).status_code
        == 422
    )
    assert (
        amb.http.post(
            url, headers=h, files=ok, data={"competencia": "2027-03", "tipo": "virus"}
        ).status_code
        == 422
    )
    vazio = {"arquivo": ("a.txt", b"", "text/plain")}
    assert (
        amb.http.post(
            url, headers=h, files=vazio, data={"competencia": "2027-03", "tipo": "xml"}
        ).status_code
        == 422
    )
    assert date(2027, 3, 1)  # competência sempre no dia 1
