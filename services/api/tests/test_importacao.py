import io
import zipfile

from tests.arquivos import chave, nfe, sped
from tests.conftest import Ambiente

CNPJ = "11.222.333/0001-81"


def _cliente(amb: Ambiente, h: dict[str, str]) -> str:
    return str(amb.http.post("/clientes", headers=h, json={"nome": "Cli", "cnpj": CNPJ}).json()["id"])


def _enviar(amb: Ambiente, h: dict[str, str], cid: str, *arquivos: tuple[str, bytes]):  # type: ignore[no-untyped-def]
    files = [("arquivos", (n, d, "application/octet-stream")) for n, d in arquivos]
    return amb.http.post(f"/clientes/{cid}/importacao", headers=h, files=files)


def _pronto(amb: Ambiente) -> tuple[dict[str, str], str]:
    esc = amb.escritorio("A")
    amb.usuario(esc, "ana@x.com")
    h = amb.entrar("ana@x.com")
    return h, _cliente(amb, h)


def test_importa_notas_guarda_o_original_e_lista(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    r = _enviar(amb, h, cid, ("1.xml", nfe(1)), ("2.xml", nfe(2)))
    assert r.status_code == 200, r.text
    rel = r.json()
    assert [n["chave"] for n in rel["notas_importadas"]] == [chave(1), chave(2)]
    assert rel["duplicadas"] == rel["invalidas"] == rel["sped"] == []
    notas = amb.http.get(f"/clientes/{cid}/notas", headers=h).json()
    assert {n["numero"] for n in notas} == {"1", "2"} and notas[0]["itens"] == 1
    assert notas[0]["situacao"] == "autorizada" and notas[0]["emissao"] == "2027-03-10"
    grupos = amb.http.get(f"/clientes/{cid}/documentos", headers=h).json()
    assert grupos[0]["competencia"] == "2027-03-01" and len(grupos[0]["documentos"]) == 2
    assert amb.http.get(f"/clientes/{cid}", headers=h).json()["tem_xml"] is True
    doc = grupos[0]["documentos"][0]["id"]
    original = amb.http.get(f"/clientes/{cid}/documentos/{doc}/arquivo", headers=h).content
    assert original in (nfe(1), nfe(2))  # o XML guardado é o enviado, byte a byte


def test_reenviar_aponta_duplicada_e_nao_grava_de_novo(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    _enviar(amb, h, cid, ("1.xml", nfe(1)))
    rel = _enviar(amb, h, cid, ("de-novo.xml", nfe(1)), ("novo.xml", nfe(2))).json()
    assert [d["arquivo"] for d in rel["duplicadas"]] == ["de-novo.xml"]
    assert rel["duplicadas"][0]["ja_importada"] is True
    assert [n["numero"] for n in rel["notas_importadas"]] == ["2"]
    assert len(amb.http.get(f"/clientes/{cid}/notas", headers=h).json()) == 2


def test_duplicada_dentro_do_mesmo_envio_e_conteudo_diferente(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    rel = _enviar(amb, h, cid, ("a.xml", nfe(1)), ("b.xml", nfe(1)), ("c.xml", nfe(1, vprod="5.00"))).json()
    assert len(rel["notas_importadas"]) == 1
    assert {d["arquivo"]: d["conteudo_identico"] for d in rel["duplicadas"]} == {
        "b.xml": True,
        "c.xml": False,
    }


def test_nota_de_outro_cnpj_e_arquivo_invalido_nao_barram_as_boas(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    alheia = nfe(3, emitente="55666777000188", destino="99888777000166")
    rel = _enviar(amb, h, cid, ("boa.xml", nfe(1)), ("alheia.xml", alheia), ("lixo.xml", b"<x/>")).json()
    assert [n["arquivo"] for n in rel["notas_importadas"]] == ["boa.xml"]
    motivos = {i["arquivo"]: i["motivo"] for i in rel["invalidas"]}
    assert "não é deste cliente" in motivos["alheia.xml"] and "Não encontrei uma NF-e" in motivos["lixo.xml"]
    assert len(amb.http.get(f"/clientes/{cid}/notas", headers=h).json()) == 1


def test_totais_que_nao_conferem_importam_com_aviso(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    rel = _enviar(amb, h, cid, ("d.xml", nfe(1, vprod="100.00", total="150.00"))).json()
    assert "difere da soma dos itens" in rel["notas_importadas"][0]["divergencias"][0]
    assert amb.http.get(f"/clientes/{cid}/notas", headers=h).json()[0]["divergencias"] == 1


def test_zip_e_sped(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("m/1.xml", nfe(1))
        z.writestr("m/2.xml", nfe(2))
    rel = _enviar(amb, h, cid, ("mes.zip", buf.getvalue()), ("efd.txt", sped())).json()
    assert len(rel["notas_importadas"]) == 2
    assert rel["sped"][0]["periodo"] == "03/2027" and rel["sped"][0]["divergencias"] == []
    tipos = {
        d["tipo"]
        for g in amb.http.get(f"/clientes/{cid}/documentos", headers=h).json()
        for d in g["documentos"]
    }
    assert tipos == {"xml", "sped"}


def test_sped_de_outro_cnpj_e_recusado(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    rel = _enviar(amb, h, cid, ("efd.txt", sped(cnpj="55666777000188"))).json()
    assert rel["sped"] == [] and "outro CNPJ" in rel["invalidas"][0]["motivo"]


def test_isolamento_e_login(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    eb = amb.escritorio("B")
    amb.usuario(eb, "b@x.com")
    hb = amb.entrar("b@x.com")
    assert _enviar(amb, hb, cid, ("1.xml", nfe(1))).status_code == 404
    assert amb.http.get(f"/clientes/{cid}/notas", headers=hb).status_code == 404
    assert (
        amb.http.post(f"/clientes/{cid}/importacao", files=[("arquivos", ("1.xml", nfe(1)))]).status_code
        == 401
    )
    assert amb.http.get(f"/clientes/{cid}/notas").status_code == 401
    assert _enviar(amb, h, cid, ("1.xml", nfe(1))).status_code == 200


def test_envio_sem_arquivos_e_recusado(amb: Ambiente) -> None:
    h, cid = _pronto(amb)
    assert amb.http.post(f"/clientes/{cid}/importacao", headers=h).status_code == 422
