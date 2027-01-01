"""Login e painel do Django com a segurança por linha ligada."""

import re
import uuid
from datetime import date
from decimal import Decimal
from urllib.parse import urlencode

import httpx
import psycopg
import pytest
from banco import abrir_sessao
from banco.autenticacao import Papel, Usuario
from banco.regras import cadastrar_regra, revisar_regra
from django.db import DatabaseError, connection, transaction

from api.painel.admin import painel
from api.painel.models import Cliente, Regra
from tests.conftest import Ambiente

CNPJ = "11.222.333/0001-81"
CONTADOR = Papel.CONTADOR_RESPONSAVEL
FORM = {
    "tributo": "cbs", "chave": "teste.aliquota", "valor": "1.5", "unidade": "percentual",
    "norma": "Norma fictícia", "descricao": "Regra de teste", "vigencia_inicio": "01/01/2027",
    "vigencia_fim": "", "cliente": "",
}  # fmt: skip


def _enviar(amb: Ambiente, h: dict[str, str], caminho: str, dados: dict[str, str]) -> httpx.Response:
    cabecalhos = {**h, "Content-Type": "application/x-www-form-urlencoded"}
    return amb.site.post(caminho, headers=cabecalhos, content=urlencode(dados))


def _entrar(amb: Ambiente, esc: uuid.UUID, email: str, papel: Papel = CONTADOR) -> dict[str, str]:
    amb.usuario(esc, email, papel)
    return amb.entrar(email)


def _regra(amb: Ambiente, esc: uuid.UUID, chave: str, revisada: bool = False) -> uuid.UUID:
    with amb.banco() as con:
        con.execute("SET ROLE agentico_app")
        with abrir_sessao(con, esc):
            linha = con.execute("SELECT id FROM usuario WHERE papel = 'contador_responsavel'").fetchone()
        assert linha is not None
        u = Usuario(linha[0], esc, "c@x.com", "C", CONTADOR)
        rid = cadastrar_regra(
            con, u, tributo="CBS", chave=chave, valor=Decimal("1"), unidade="percentual",
            norma="Norma fictícia", descricao="d", vigencia_inicio=date(2027, 1, 1),
        )  # fmt: skip
        if revisada:
            revisar_regra(con, u, rid)
        con.commit()
    return rid


def test_quem_nao_entrou_vai_para_o_login_do_app(amb: Ambiente) -> None:
    r = amb.site.get("/admin/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith("/admin/login/")
    r = amb.site.get(r.headers["location"], follow_redirects=False)
    assert r.headers["location"] == "/login?proximo=/admin/"


def test_so_administrador_e_contador_entram_no_painel(amb: Ambiente) -> None:
    esc = amb.escritorio("A")
    for email, papel, status in (
        ("u@x.com", Papel.USUARIO, 403),
        ("a@x.com", Papel.ADMINISTRADOR, 200),
        ("c@x.com", CONTADOR, 200),
    ):
        h = _entrar(amb, esc, email, papel)
        tela = "/admin/" if status == 200 else "/admin/login/?next=/admin/"
        assert amb.site.get(tela, headers=h).status_code == status
        assert amb.site.get("/admin/painel/regra/", headers=h).status_code == (200 if status == 200 else 302)


def test_sem_escritorio_na_transacao_o_orm_nao_ve_nada(amb: Ambiente) -> None:
    esc = amb.escritorio("A")
    h = _entrar(amb, esc, "c@x.com")
    amb.http.post("/clientes", headers=h, json={"nome": "Cliente Fictício", "cnpj": CNPJ})
    _regra(amb, esc, "r1")
    assert "Cliente Fictício" in amb.site.get("/admin/painel/cliente/", headers=h).text
    # Depois do pedido, nada do escritório ficou na conexão do Django.
    assert Cliente.objects.count() == 0 and Regra.objects.count() == 0
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user, coalesce(current_setting('app.escritorio_id', true), '')")
        assert cursor.fetchone() == ("agentico_app", "")
        cursor.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        assert cursor.fetchone() == (False, False)


def test_o_painel_nao_grava_em_outro_escritorio(amb: Ambiente) -> None:
    ea, eb = amb.escritorio("A"), amb.escritorio("B")
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('app.escritorio_id', %s, true)", [str(ea)])
        with pytest.raises(DatabaseError, match="row-level security"), transaction.atomic():
            Cliente.objects.create(escritorio_id=eb, nome="Invasor")


def test_um_escritorio_nao_ve_nem_abre_nada_do_outro(amb: Ambiente) -> None:
    ea, eb = amb.escritorio("A"), amb.escritorio("B")
    ha, hb = _entrar(amb, ea, "a@x.com"), _entrar(amb, eb, "b@x.com")
    cid = amb.http.post("/clientes", headers=ha, json={"nome": "Cliente de A", "cnpj": CNPJ}).json()["id"]
    rid = _regra(amb, ea, "segredo.de.a")
    for tela, texto in (("cliente", "Cliente de A"), ("regra", "segredo.de.a"), ("usuario", "a@x.com")):
        assert texto in amb.site.get(f"/admin/painel/{tela}/", headers=ha).text
        assert texto not in amb.site.get(f"/admin/painel/{tela}/", headers=hb).text
    assert "Cliente de A" not in amb.site.get("/admin/painel/regra/add/", headers=hb).text
    for caminho in (f"cliente/{cid}/change/", f"regra/{rid}/change/", f"regra/{rid}/history/"):
        assert amb.site.get(f"/admin/painel/{caminho}", headers=ha).status_code == 200
        r = amb.site.get(f"/admin/painel/{caminho}", headers=hb, follow_redirects=True)
        assert "segredo.de.a" not in r.text and "Cliente de A" not in r.text
    # Nem com o endereço certo e um envio direto.
    _enviar(amb, hb, f"/admin/painel/regra/{rid}/change/", {**FORM, "valor": "99"})
    _enviar(amb, hb, f"/admin/painel/regra/{rid}/delete/", {"post": "yes"})
    with amb.banco() as con:
        assert con.execute("SELECT valor FROM regra WHERE id = %s", (rid,)).fetchone() == (Decimal(1),)


def test_cria_altera_e_registra_quem_mudou(amb: Ambiente) -> None:
    ea, eb = amb.escritorio("A"), amb.escritorio("B")
    ha, hb = _entrar(amb, ea, "a@x.com"), _entrar(amb, eb, "b@x.com")
    r = _enviar(amb, ha, "/admin/painel/regra/add/", FORM)
    assert r.status_code == 302, re.findall(r"errorlist.*", r.text)
    with amb.banco() as con:
        rid, esc, tributo, valor, revisado = con.execute(
            "SELECT id, escritorio_id, tributo, valor, revisado_por FROM regra"
        ).fetchone()  # type: ignore[misc]
    assert (esc, tributo, valor, revisado) == (ea, "CBS", Decimal("1.5"), None)
    r = _enviar(amb, ha, f"/admin/painel/regra/{rid}/change/", {**FORM, "valor": "2"})
    assert r.status_code == 302
    with amb.banco() as con:
        assert con.execute("SELECT valor FROM regra").fetchone() == (Decimal(2),)
        assert con.execute("SELECT DISTINCT escritorio_id FROM django_admin_log").fetchall() == [(ea,)]
    assert "teste.aliquota" in amb.site.get("/admin/", headers=ha).text  # ações recentes
    assert "teste.aliquota" not in amb.site.get("/admin/", headers=hb).text


def test_vigencia_invertida_e_recusada_com_mensagem(amb: Ambiente) -> None:
    h = _entrar(amb, amb.escritorio("A"), "c@x.com")
    r = _enviar(amb, h, "/admin/painel/regra/add/", {**FORM, "vigencia_fim": "31/12/2026"})
    assert r.status_code == 200 and "não pode ser antes do início" in r.text


def test_so_o_contador_revisa_e_a_regra_revisada_nao_muda(amb: Ambiente) -> None:
    esc = amb.escritorio("A")
    contador = _entrar(amb, esc, "c@x.com")
    administrador = _entrar(amb, esc, "a@x.com", Papel.ADMINISTRADOR)
    rid = _regra(amb, esc, "r1")
    revisar = {"action": "revisar", "_selected_action": str(rid)}

    def revisada() -> bool:
        with amb.banco() as con:
            linha = con.execute("SELECT revisado_por IS NOT NULL FROM regra WHERE id = %s", (rid,)).fetchone()
        return bool(linha and linha[0])

    _enviar(amb, administrador, "/admin/painel/regra/", revisar)
    assert not revisada()
    _enviar(amb, contador, "/admin/painel/regra/", revisar)
    assert revisada()
    for h in (contador, administrador):
        assert _enviar(amb, h, f"/admin/painel/regra/{rid}/change/", FORM).status_code == 403
        assert _enviar(amb, h, f"/admin/painel/regra/{rid}/delete/", {"post": "yes"}).status_code == 403
        assert 'name="valor"' not in amb.site.get(f"/admin/painel/regra/{rid}/change/", headers=h).text
    with amb.banco() as con:
        assert con.execute("SELECT count(*), max(valor) FROM regra").fetchone() == (1, Decimal(1))


def test_botao_de_revisar_dentro_da_regra_grava_e_revisa(amb: Ambiente) -> None:
    esc = amb.escritorio("A")
    contador = _entrar(amb, esc, "c@x.com")
    administrador = _entrar(amb, esc, "a@x.com", Papel.ADMINISTRADOR)
    rid = _regra(amb, esc, "r1")
    tela = f"/admin/painel/regra/{rid}/change/"
    assert 'name="_revisar"' in amb.site.get(tela, headers=contador).text
    do_administrador = amb.site.get(tela, headers=administrador).text
    assert 'name="_revisar"' not in do_administrador and "contador responsável" in do_administrador

    def estado() -> tuple[object, ...] | None:
        with amb.banco() as con:
            return con.execute(
                "SELECT valor, revisado_por IS NOT NULL FROM regra WHERE id = %s", (rid,)
            ).fetchone()

    envio = {**FORM, "_revisar": "1"}
    assert _enviar(amb, administrador, tela, envio).status_code == 403
    assert estado() == (Decimal(1), False)  # a recusa também desfaz a alteração
    assert _enviar(amb, contador, tela, envio).status_code == 302
    assert estado() == (Decimal("1.5"), True)
    assert 'name="_revisar"' not in amb.site.get(tela, headers=contador).text


def test_botao_de_revisar_avisa_quando_as_datas_se_sobrepoem(amb: Ambiente) -> None:
    esc = amb.escritorio("A")
    h = _entrar(amb, esc, "c@x.com")
    _regra(amb, esc, "teste.aliquota", revisada=True)
    rid = _regra(amb, esc, "teste.aliquota")
    r = _enviar(amb, h, f"/admin/painel/regra/{rid}/change/", {**FORM, "_revisar": "1"})
    assert r.status_code == 302
    with amb.banco() as con:
        linha = con.execute("SELECT revisado_por FROM regra WHERE id = %s", (rid,)).fetchone()
    assert linha == (None,)


def test_revisar_regra_que_se_sobrepoe_avisa_e_nao_derruba_as_outras(amb: Ambiente) -> None:
    esc = amb.escritorio("A")
    h = _entrar(amb, esc, "c@x.com")
    _regra(amb, esc, "igual", revisada=True)
    repetida, outra = _regra(amb, esc, "igual"), _regra(amb, esc, "outra")
    corpo = [("action", "revisar"), ("_selected_action", str(repetida)), ("_selected_action", str(outra))]
    cabecalhos = {**h, "Content-Type": "application/x-www-form-urlencoded"}
    r = amb.site.post("/admin/painel/regra/", headers=cabecalhos, content=urlencode(corpo))
    assert r.status_code == 302
    with amb.banco() as con:
        feitas = {x[0] for x in con.execute("SELECT id FROM regra WHERE revisado_por IS NOT NULL")}
    assert outra in feitas and repetida not in feitas


def test_painel_nao_tem_conteudo_de_cliente(amb: Ambiente) -> None:
    h = _entrar(amb, amb.escritorio("A"), "c@x.com")
    cid = amb.http.post("/clientes", headers=h, json={"nome": "C", "cnpj": CNPJ}).json()["id"]
    amb.http.post(
        f"/clientes/{cid}/documentos", headers=h,
        files={"arquivo": ("balancete-secreto.pdf", b"x", "application/pdf")},
        data={"competencia": "2027-03", "tipo": "balancete"},
    )  # fmt: skip
    tabelas = {m._meta.db_table for m in painel._registry}
    assert tabelas == {"usuario", "cliente", "regra", "norma", "dispositivo"}
    for modelo in painel._registry:
        r = amb.site.get(f"/admin/painel/{modelo._meta.model_name}/", headers=h)
        assert r.status_code == 200 and "balancete-secreto" not in r.text
    assert "balancete-secreto" not in amb.site.get(f"/admin/painel/cliente/{cid}/change/", headers=h).text
    assert amb.site.get("/admin/painel/documento/", headers=h).status_code == 404


def test_cadastros_e_normas_sao_so_leitura(amb: Ambiente) -> None:
    h = _entrar(amb, amb.escritorio("A"), "c@x.com")
    cid = amb.http.post("/clientes", headers=h, json={"nome": "C", "cnpj": CNPJ}).json()["id"]
    for tela in ("usuario", "cliente", "norma", "dispositivo"):
        assert amb.site.get(f"/admin/painel/{tela}/add/", headers=h).status_code == 403
    assert _enviar(amb, h, f"/admin/painel/cliente/{cid}/change/", {"nome": "Outro"}).status_code == 403
    assert _enviar(amb, h, f"/admin/painel/cliente/{cid}/delete/", {"post": "yes"}).status_code == 403


def test_painel_exige_csrf_e_sair_encerra_a_sessao(amb: Ambiente) -> None:
    h = _entrar(amb, amb.escritorio("A"), "c@x.com")
    sem = {"Cookie": h["Cookie"]}
    assert _enviar(amb, sem, "/admin/painel/regra/add/", FORM).status_code == 403
    assert _enviar(amb, h, "/admin/logout/", {}).headers["location"] == "/login"
    assert amb.http.get("/eu", headers=h).status_code == 401  # o cookie antigo não volta a valer


def test_todo_modelo_do_painel_tem_tipo_de_conteudo(amb: Ambiente) -> None:
    with amb.banco() as con:
        linhas = con.execute("SELECT model FROM django_content_type WHERE app_label = 'painel'")
        tipos = {x[0] for x in linhas}
    assert tipos == {m._meta.model_name for m in painel._registry}


def test_registro_do_painel_e_isolado_no_banco(amb: Ambiente) -> None:
    ea, eb = amb.escritorio("A"), amb.escritorio("B")
    h = _entrar(amb, ea, "a@x.com")
    _enviar(amb, h, "/admin/painel/regra/add/", FORM)
    with amb.banco() as con:
        con.execute("SET ROLE agentico_app")
        con.commit()
        for esc, esperado in ((ea, 1), (eb, 0)):
            with abrir_sessao(con, esc):
                assert con.execute("SELECT count(*) FROM django_admin_log").fetchone() == (esperado,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            con.execute("DELETE FROM django_admin_log")
