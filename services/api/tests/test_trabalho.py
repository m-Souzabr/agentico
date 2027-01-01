"""Tarefas, notícias ligadas a clientes, monitoramento e carga de norma. Dados FICTÍCIOS."""

from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from tests.cena_fiscal import Cena
from tests.conftest import Ambiente
from tests.test_dominio import _balancete


@pytest.fixture()
def cena(amb: Ambiente) -> Cena:
    amb.config.buscar_noticias = lambda _url: b"<rss><channel></channel></rss>"
    return Cena(amb)


def _noticia(cena: Cena, titulo: str, dia: str = "2027-07-08") -> str:
    with cena.amb.banco() as con:
        linha = con.execute(
            "INSERT INTO noticia (link, titulo, resumo, publicada_em, origem)"
            " VALUES (%s, %s, '', %s, 'rss') RETURNING id",
            (f"https://www.gov.br/{abs(hash(titulo))}", titulo, f"{dia}T12:00:00+00:00"),
        ).fetchone()
        con.commit()
    assert linha is not None
    return str(linha[0])


def test_tarefas_criar_concluir_e_mudar_prazo(cena: Cena) -> None:
    cid = cena.cliente("Serra", "simples")
    assert len(cena.get("/tarefas")) == 3  # balancete, XML e PGDAS-D
    cena.post("/tarefas", {"titulo": "Ligar", "cliente_id": cid, "prazo": "2027-07-01"}, status=201)
    t = next(t for t in cena.get("/tarefas") if t["titulo"] == "Ligar")
    assert t["atrasada"] and not t["automatica"] and t["cliente_nome"] == "Serra"
    cena.post(f"/tarefas/{t['id']}", {"prazo": "2027-08-01"})
    cena.post(f"/tarefas/{t['id']}", {"estado": "concluida"})
    t = next(t for t in cena.get("/tarefas") if t["titulo"] == "Ligar")
    assert (t["estado"], t["prazo"], t["atrasada"]) == ("concluida", "2027-08-01", False)
    cena.post(f"/tarefas/{t['id']}", {"estado": "x"}, status=422)
    cena.post("/tarefas", {"titulo": ""}, status=422)
    cena.get("/tarefas?cliente_id=x", status=422)


def test_noticia_aponta_os_clientes_pelo_regime_e_vira_uma_tarefa(cena: Cena) -> None:
    cena.cliente("Serra", "simples")
    cena.cliente("Clinica", "presumido")
    n = _noticia(cena, "Prazo para optantes do Simples Nacional")
    _noticia(cena, "Simples Nacional: notícia velha", "2027-01-01")
    _noticia(cena, "Receita inaugura unidade")
    (c,) = cena.get(f"/noticias/{n}/clientes")
    assert (c["nome"], c["motivos"]) == ("Serra", ["É do Simples Nacional"])
    da_lei = [t for t in cena.get("/tarefas") if t["tipo"] == "legislacao"]
    assert [t["titulo"] for t in da_lei] == ["Avaliar: Prazo para optantes do Simples Nacional"]
    assert "Clientes: Serra" in da_lei[0]["detalhe"] and da_lei[0]["prazo"] == "2027-07-17"
    lista = cena.get("/noticias")["noticias"]
    assert [t["nome"] for t in next(x for x in lista if x["id"] == n)["temas"]] == ["Simples Nacional"]
    cena.get(f"/noticias/{cena.ids['Serra']}/clientes", status=404)


def test_monitorar_roda_para_todos_os_escritorios_sem_repetir(cena: Cena) -> None:
    cena.cliente("Serra", "simples")
    _noticia(cena, "Nova alíquota publicada")
    outro = cena.amb.escritorio("B")
    cena.amb.usuario(outro, "bia@y.com")
    saida = StringIO()
    call_command("monitorar", stdout=saida, stderr=StringIO())
    assert sorted(x.split(": ")[1] for x in saida.getvalue().splitlines()) == [
        "0 da legislação, 0 pendências abertas, 0 resolvidas",
        "1 da legislação, 3 pendências abertas, 0 resolvidas",
    ]
    saida = StringIO()
    call_command("monitorar", stdout=saida, stderr=StringIO())
    assert "1 da legislação" not in saida.getvalue() and "3 pendências" not in saida.getvalue()


def test_balancete_da_pagina_do_cliente_e_guardado_mesmo_sem_numeros(cena: Cena) -> None:
    cid = cena.cliente("Serra", "simples")
    r = cena.amb.http.post(
        f"/clientes/{cid}/documentos", headers=cena.joao,
        data={"tipo": "balancete", "competencia": "2027-03"},
        files={"arquivo": ("b.xlsx", _balancete(), "application/octet-stream")},
    )  # fmt: skip
    assert r.status_code == 201 and "números dele não entraram" in r.json()["aviso"]
    assert cena.get(f"/clientes/{cid}")["tem_balancete"] is True


def test_carregar_norma_mostra_antes_e_so_grava_com_o_pedido(cena: Cena, tmp_path: Path) -> None:
    arquivo = tmp_path / "lei.html"
    arquivo.write_text("<p>Art. 1º Fica criado o teste fictício.</p><p>§ 1º Só para biscoitos.</p>")
    opcoes = ["--tipo", "teste", "--numero", "10", "--ano", "2025", "--ementa", "Norma fictícia",
              "--fonte-url", "https://exemplo.gov.br/lei", "--vigencia-inicio", "2025-01-16"]  # fmt: skip

    def carregar(*extra: str) -> str:
        saida = StringIO()
        call_command("carregar_norma", str(arquivo), *opcoes, *extra, stdout=saida, stderr=saida)
        return saida.getvalue()

    assert "Nada foi gravado" in carregar() and cena.get("/normas") == []
    assert "2 gravado(s)" in carregar("--gravar")
    (t,) = cena.get("/normas/busca?q=quem vende biscoitos")
    assert (t["norma"], t["referencia"]) == ("TESTE 10/2025", "Art. 1º, § 1º")
    arquivo.write_text("<p>Art. 1º Outro texto.</p><p>§ 1º Só para biscoitos.</p>")
    assert "não mexi, já existe com outro texto: Art. 1º" in carregar("--gravar")
    opcoes[opcoes.index("https://exemplo.gov.br/lei")] = "http://x"
    with pytest.raises(CommandError, match="https"):
        carregar()
