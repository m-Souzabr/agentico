"""O que é próprio do servidor: cookies, CSRF, limites, interface e resposta aos poucos."""

import asyncio
import socket
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from django.core.management import CommandError, call_command
from django.test import override_settings

from api import views
from api.asgi import limitar_corpo
from tests.conftest import SENHA, Ambiente

CNPJ = "11.222.333/0001-81"


def _entrou(amb: Ambiente) -> dict[str, str]:
    amb.usuario(amb.escritorio("A"), "ana@x.com")
    return amb.entrar("ana@x.com")


def test_cookie_da_sessao_e_protegido_e_o_token_nao_vai_no_corpo(amb: Ambiente) -> None:
    amb.usuario(amb.escritorio("A"), "ana@x.com")
    r = amb.http.post("/login", json={"email": "ana@x.com", "senha": SENHA})
    (cookie,) = [c for c in r.headers.get_list("set-cookie") if c.startswith("agentico_sessao=")]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Max-Age=43200" in cookie
    assert set(r.json()) == {"usuario"} and r.headers["cache-control"] == "no-store"


def test_toda_mudanca_exige_o_token_de_csrf(amb: Ambiente) -> None:
    h = _entrou(amb)
    sem = {"Cookie": h["Cookie"], "X-CSRFToken": ""}
    assert amb.http.post("/clientes", headers=sem, json={"nome": "X", "cnpj": CNPJ}).status_code == 403
    assert amb.http.post("/logout", headers=sem).status_code == 403
    outro_site = {**h, "Origin": "https://site-malicioso.example"}
    assert amb.http.post("/clientes", headers=outro_site, json={"nome": "X", "cnpj": CNPJ}).status_code == 403
    credenciais = {"email": "ana@x.com", "senha": SENHA}
    assert amb.http.post("/login", headers={"X-CSRFToken": ""}, json=credenciais).status_code == 403
    assert amb.http.get("/clientes", headers=h).json() == []


def test_sessao_diz_quem_entrou_sem_dar_erro(amb: Ambiente) -> None:
    h = _entrou(amb)
    assert amb.http.get("/sessao").json() == {"usuario": None}
    assert amb.http.get("/sessao", headers=h).json()["usuario"]["email"] == "ana@x.com"


def test_token_adulterado_ou_assinado_com_outra_chave_nao_entra(amb: Ambiente) -> None:
    h = _entrou(amb)
    assert amb.http.get("/eu", headers={**h, "Cookie": h["Cookie"][:-3] + "abc"}).status_code == 401
    with override_settings(SECRET_KEY="outra-chave"):
        assert amb.http.get("/eu", headers=h).status_code == 401


def test_papel_sem_permissao_no_banco_vira_403(amb: Ambiente, monkeypatch: pytest.MonkeyPatch) -> None:
    from banco.autenticacao import PermissaoNegada

    def negar(*_a: Any, **_k: Any) -> None:
        raise PermissaoNegada("O papel usuario não pode executar aprovar")

    h = _entrou(amb)
    monkeypatch.setattr(views, "listar_clientes", negar)
    r = amb.http.get("/clientes", headers=h)
    assert r.status_code == 403 and "não pode executar" in r.json()["detail"]


def test_importacao_aceita_200_arquivos_e_recusa_mais(amb: Ambiente) -> None:
    h = _entrou(amb)
    cid = amb.http.post("/clientes", headers=h, json={"nome": "C", "cnpj": CNPJ}).json()["id"]

    def enviar(n: int) -> httpx.Response:
        lote = [("arquivos", (f"{i}.xml", b"<x/>", "text/xml")) for i in range(n)]
        return amb.http.post(f"/clientes/{cid}/importacao", headers=h, files=lote)

    assert len(enviar(200).json()["invalidas"]) == 200
    for n in (201, 230):
        r = enviar(n)
        assert r.status_code == 422 and "detail" in r.json()


def test_endereco_desconhecido_da_api_responde_json(amb: Ambiente) -> None:
    for r in (amb.http.get("/nao-existe"), amb.http.post("/nao-existe")):
        assert r.status_code == 404 and r.json()["detail"] == "Endereço não encontrado"


def test_saude(amb: Ambiente) -> None:
    assert amb.http.get("/saude").json() == {"ok": True}


def test_interface_responde_as_paginas_do_react(amb: Ambiente, tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<title>Agentico</title>")
    with override_settings(PASTA_DA_INTERFACE=tmp_path):
        for caminho in ("/", "/login", "/pareceres/abc"):
            r = amb.site.get(caminho)
            assert r.status_code == 200 and "Agentico" in r.text and r.headers["cache-control"] == "no-cache"
        assert amb.site.get("/assets/nao-existe.js").status_code == 404
    assert "color" in amb.site.get("/static/admin/css/base.css").text


def test_corpo_grande_demais_e_barrado_antes_do_django() -> None:
    chegou: list[int] = []

    async def app(_scope: Any, receive: Any, _send: Any) -> None:
        while (m := await receive())["type"] == "http.request":
            chegou.append(len(m["body"]))

    async def pedir(cabecalhos: list[tuple[bytes, bytes]]) -> list[Any]:
        enviados: list[Any] = []

        async def receive() -> Any:
            return {"type": "http.request", "body": b"x" * 6, "more_body": True}

        async def send(m: Any) -> None:
            enviados.append(m)

        await limitar_corpo(app, maximo=10)({"type": "http", "headers": cabecalhos}, receive, send)
        return enviados

    assert asyncio.run(pedir([(b"content-length", b"11")]))[0]["status"] == 413
    assert chegou == []
    asyncio.run(pedir([(b"transfer-encoding", b"chunked")]))  # sem tamanho declarado: conta o que chega
    assert chegou == [6]


@pytest.fixture()
def no_ar(amb: Ambiente) -> Any:
    """O servidor de verdade, em ASGI, como em produção."""
    from api.asgi import application

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    servidor = uvicorn.Server(uvicorn.Config(application, port=porta, log_level="warning"))
    fio = threading.Thread(target=servidor.run, daemon=True)
    fio.start()
    while not servidor.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{porta}"
    servidor.should_exit = True
    fio.join(10)


def test_resposta_chega_aos_poucos(amb: Ambiente, no_ar: str) -> None:
    h = _entrou(amb)
    assert httpx.get(f"{no_ar}/api/resposta-de-teste").status_code == 401
    momentos, texto = [], ""
    with httpx.stream("GET", f"{no_ar}/api/resposta-de-teste", headers=h) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        for pedaco in r.iter_text():
            momentos.append(time.monotonic())
            texto += pedaco
    palavras = views.TEXTO_DE_TESTE.split(" ")
    assert texto.count('data: {"texto"') == len(palavras) and "event: fim" in texto
    assert len(momentos) > len(palavras) / 2
    assert momentos[-1] - momentos[0] > views.INTERVALO_DE_TESTE_S * len(palavras) / 2


def test_lote_de_100_mb_pelo_servidor_real(amb: Ambiente, no_ar: str) -> None:
    h = _entrou(amb)
    cid = amb.http.post("/clientes", headers=h, json={"nome": "C", "cnpj": CNPJ}).json()["id"]
    bloco = b"x" * (25 * 1024 * 1024)
    lote = [("arquivos", (f"{i}.xml", bloco + bytes([i]), "text/xml")) for i in range(4)]
    r = httpx.post(f"{no_ar}/api/clientes/{cid}/importacao", headers=h, files=lote, timeout=60)
    assert r.status_code == 200 and len(r.json()["invalidas"]) == 4


def test_comandos_criam_o_primeiro_acesso(amb: Ambiente, monkeypatch: pytest.MonkeyPatch) -> None:
    call_command("migrate")  # nada pendente: não falha nem usa as migrações do Django
    with pytest.raises(CommandError):
        call_command("makemigrations")
    monkeypatch.setenv("AGENTICO_SENHA", "curta")
    opcoes = {"escritorio": "Escritório Fictício", "email": "Chefe@x.com", "nome": "Chefe"}
    with pytest.raises(CommandError, match="ao menos 10"):
        call_command("criar_acesso", **opcoes)
    monkeypatch.setenv("AGENTICO_SENHA", SENHA)
    call_command("criar_acesso", **opcoes)
    call_command("criar_acesso", **{**opcoes, "email": "outro@x.com"}, se_vazio=True)  # já há um acesso
    assert amb.http.get("/eu", headers=amb.entrar("chefe@x.com")).json()["papel"] == "contador_responsavel"
    with amb.banco() as con:
        assert con.execute("SELECT count(*) FROM escritorio").fetchone() == (1,)
