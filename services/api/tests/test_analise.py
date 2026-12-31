"""Análise da carteira, relatório e plano pelo HTTP. Empresas, números e alíquotas FICTÍCIOS."""

from datetime import date
from typing import Any

import pytest

from tests.cena_fiscal import CNPJS, Cena
from tests.conftest import Ambiente


@pytest.fixture()
def cena(amb: Ambiente) -> Cena:
    return Cena(amb)


def _carteira(cena: Cena) -> dict[str, dict[str, Any]]:
    return {c["nome"]: c for c in cena.get("/carteira/analise")["clientes"]}


def _tipos(c: dict[str, Any]) -> list[str]:
    return [m["tipo"] for m in c["motivos"]]


def _tres_clientes(cena: Cena) -> None:
    cena.regras()
    cena.cliente("Serra", "simples")
    cena.meses("Serra", das=True)
    cena.nota("Serra", "300", CNPJS["Loja"], 1)
    cena.nota("Serra", "100", None, 2)
    cena.cliente("Clinica", "presumido")
    cena.meses("Clinica", n=3, receita="10000", compras="1000")
    cena.cliente("Loja", "real")


def test_ordena_pelo_que_pede_atencao_e_diz_o_porque(cena: Cena) -> None:
    _tres_clientes(cena)
    r = cena.get("/carteira/analise")
    assert (r["periodo"], r["prazo_da_opcao"]) == ("2027-07-01", "2027-09-30")
    c = {x["nome"]: x for x in r["clientes"]}
    # A Serra tem prazo perto; a Clínica, o maior valor; a Loja, nada para estimar.
    assert list(c) == ["Serra", "Clinica", "Loja"]
    # Crédito 3600 x 15% = 540; a mais 6000 x (15% - 2%) = 780, um quarto a consumidores: 540 - 195.
    assert (c["Serra"]["situacao"], c["Serra"]["valor"]) == ("decidir", "345.00")
    assert (c["Serra"]["confianca"], c["Serra"]["prazo"]) == ("alta", "2027-09-30")
    assert _tipos(c["Serra"]) == ["atencao", "impacto", "regime"]
    # Hoje 60000 x 4% = 2400; CBS e IBS (60000 - 6000) x 15% = 8100.
    assert (c["Clinica"]["situacao"], c["Clinica"]["valor"]) == ("perde", "-5700.00")
    p = c["Clinica"]["projecao"]
    assert (p["mensal"], p["anual"], p["sobre_receita"]) == ("-950.00", "-11400.00", "-0.0950")
    assert p["reajuste"] == "0.1118"  # 5700 / (60000 x 85%)
    assert _tipos(c["Clinica"]) == ["impacto", "preco"]
    assert "11,18%" in c["Clinica"]["motivos"][1]["texto"]
    assert c["Loja"]["motivos"] == [{"tipo": "dados", "texto": "Falta o balancete"}]
    assert r["totais"] == {"atencao": 1, "impacto": 2, "preco": 1, "regime": 1, "revisao": 0, "dados": 1}


def test_sem_regra_revisada_ou_sem_dado_diz_o_que_falta(cena: Cena) -> None:
    cena.regra("CBS", "aliquota", "10", date(2027, 1, 1), revisar=False)
    cena.cliente("Clinica", "presumido")
    cena.meses("Clinica")
    cena.cliente("Padaria", "simples")
    cena.meses("Padaria", das=True)
    cena.cliente("Loja", None)
    c = _carteira(cena)
    assert "Falta regra revisada" in c["Clinica"]["motivo"] and "CBS aliquota" in c["Clinica"]["motivo"]
    assert "quem compra" in c["Padaria"]["motivo"]
    assert c["Loja"]["motivo"] == "Falta o regime tributário"
    assert all(x["valor"] is None for x in c.values())


def test_perfil_completa_o_que_faltava(cena: Cena) -> None:
    cena.regras()
    cid = cena.cliente("Padaria", None)
    cena.meses("Padaria", das=True)
    r = cena.post(f"/clientes/{cid}/perfil", {"regime": "simples", "compradores": "consumidores"})
    assert (r["regime"], r["compradores"]) == ("simples", "consumidores")
    # Só consumidores: 540 de crédito não paga os 780 a mais.
    a = cena.get(f"/clientes/{cid}/analise")
    assert (a["situacao"], a["valor"]) == ("sem_mudanca", "0.00")
    cena.post(f"/clientes/{cid}/perfil", {"regime": "mei", "compradores": None}, status=422)
    cena.post(f"/clientes/{cid}/perfil", {"regime": "real"}, status=422)


def test_classificacao_e_tarefa_atrasada_viram_motivo(cena: Cena) -> None:
    cid = cena.cliente("Serra", "simples")
    cena.nota("Serra", "300", None, 1, classe="200001")
    cena.post("/tarefas", {"titulo": "Ligar", "cliente_id": cid, "prazo": "2027-07-01"}, status=201)
    c = _carteira(cena)["Serra"]
    assert _tipos(c) == ["atencao", "revisao", "dados"]


def test_outro_escritorio_nao_ve_a_analise(cena: Cena) -> None:
    cid = cena.cliente("Serra", "simples")
    outro = cena.amb.escritorio("B")
    cena.amb.usuario(outro, "bia@y.com")
    bia = cena.amb.entrar("bia@y.com")
    assert cena.get("/carteira/analise", quem=bia)["clientes"] == []
    for caminho in ("analise", "orientacoes"):
        cena.get(f"/clientes/{cid}/{caminho}", quem=bia, status=404)
    cena.post(f"/clientes/{cid}/checklist", quem=bia, status=404)
    assert cena.get("/tarefas", quem=bia) == []


# Workflows


def test_simulacao_aprovada_vira_relatorio_e_regra_nova_pede_revisao(cena: Cena) -> None:
    _tres_clientes(cena)
    cena.nota("Clinica", "50", None, 9)
    d = cena.ate_a_aprovacao("simulacao", "Clinica", periodo="2027-07")
    e2 = d["etapas"][1]
    assert e2["resultado"]["analise"]["valor"] == "-5700.00" and len(e2["regras"]) == 4
    assert cena.get("/pareceres") == []  # nada sai antes da aprovação
    cena.post(f"/workflows/{d['id']}/aprovar", quem=cena.marcia)
    (p,) = cena.get("/pareceres")
    assert (p["cliente_nome"], p["competencia"], p["validade"]) == ("Clinica", "2027-07-01", "2028-01-01")
    p = cena.get(f"/pareceres/{p['id']}")
    for bloco in ("Conclusão", "Situação atual", "Resultado", "Projeções", "Recomendações", "Providências"):
        assert f"## {bloco}" in p["conteudo_md"]
    assert "- CBS e IBS, no semestre: R$ 8.100,00" in p["conteudo_md"]
    assert "Plenário do STF" in p["conteudo_md"]
    assert "R$ 5.700,00 a mais" in p["conteudo_md"]
    assert "- Diferença no semestre: −R$ 5.700,00" in p["conteudo_md"]
    assert "balancete.arq" in p["fontes"] and "Norma fictícia" in p["fontes"] and p["aprovador"]
    cena.post(f"/workflows/{d['id']}/desfazer", {"motivo": "Rever"}, quem=cena.marcia)
    assert cena.get("/pareceres")[0]["estado"] == "revisar"
    assert "atencao" in _tipos(_carteira(cena)["Clinica"])


def test_mudar_o_semestre_exige_calcular_de_novo_antes_de_aprovar(cena: Cena) -> None:
    _tres_clientes(cena)
    cena.nota("Clinica", "50", None, 9)
    d = cena.ate_a_aprovacao("simulacao", "Clinica", periodo="2027-07")
    a = d["id"]
    cena.post(f"/workflows/{a}/perguntas/periodo", {"resposta": "2027-10"})
    assert [e["estado"] for e in cena.get(f"/workflows/{a}")["etapas"]] == ["pendente"] * 4
    cena.post(f"/workflows/{a}/aprovar", quem=cena.marcia, status=409)
    assert cena.get("/pareceres") == []


def test_simulacao_sem_regra_espera_dado_com_o_motivo(cena: Cena) -> None:
    cid = cena.cliente("Clinica", "presumido")
    cena.meses("Clinica")
    cena.nota("Clinica", "50", None, 9)
    a = cena.post("/workflows", {"workflow": "simulacao", "cliente_id": cid}, status=201)["id"]
    cena.post(f"/workflows/{a}/perguntas/periodo", {"resposta": "2027-07"})
    cena.post(f"/workflows/{a}/etapas/1/executar", status=202)
    e2 = cena.post(f"/workflows/{a}/etapas/2/executar", status=202)["etapas"][1]
    assert e2["estado"] == "aguardando_dados"
    assert "Falta regra revisada" in e2["resultado"]["pendencias"][0]


def test_revisao_das_notas_respeita_a_decisao_do_contador(cena: Cena) -> None:
    cid = cena.cliente("Serra", "simples")
    cena.nota("Serra", "300", None, 1, classe="200001")
    cena.nota("Serra", "200", None, 2, classe="200002")
    cena.nota("Serra", "100", None, 3)
    d = cena.ate_a_aprovacao("revisao_notas", "Serra")
    r = d["etapas"][1]["resultado"]
    assert (r["itens"], r["com_problema"]) == (3, 2) and [e["nota"] for e in r["erros"]] == ["1", "2"]
    cena.post(f"/workflows/{d['id']}/salvar", {"premissas": {f"item:{r['erros'][1]['id']}": "manter"}})
    cena.post(f"/workflows/{d['id']}/aprovar", quem=cena.marcia)
    (p,) = cena.get("/pareceres")
    md = cena.get(f"/pareceres/{p['id']}")["conteudo_md"]
    assert "Nota 1, item 1" in md and "Nota 2, item 1" not in md and "- Itens a corrigir: 1" in md
    assert "Corrigir a classificação de 1 itens das notas" in {
        t["titulo"] for t in cena.get(f"/tarefas?cliente_id={cid}")
    }


def test_plano_aprovado_abre_tarefas_e_registra_a_orientacao(cena: Cena) -> None:
    _tres_clientes(cena)
    cid = cena.ids["Clinica"]
    cena.nota("Clinica", "50", None, 9)
    s = cena.ate_a_aprovacao("simulacao", "Clinica", periodo="2027-07")
    cena.post(f"/workflows/{s['id']}/aprovar", quem=cena.marcia)
    cena.post(f"/clientes/{cid}/checklist", status=201)
    antes = len(cena.get(f"/tarefas?cliente_id={cid}"))
    d = cena.ate_a_aprovacao("plano_acao", "Clinica", prazo_comunicado="2027-07-20")
    r = d["etapas"][1]["resultado"]
    assert "R$ 5.700,00 a mais" in r["comunicado"]
    tirada = r["tarefas"][1]
    premissas = {"comunicado": "Texto do contador", f"tarefa:{tirada['id']}": "manter"}
    cena.post(f"/workflows/{d['id']}/salvar", {"premissas": premissas})
    assert cena.get(f"/clientes/{cid}/orientacoes") == []
    cena.post(f"/workflows/{d['id']}/aprovar", quem=cena.marcia)
    (o,) = cena.get(f"/clientes/{cid}/orientacoes")
    assert (o["texto"], o["origem"]) == ("Texto do contador", "plano")
    lista = cena.get(f"/tarefas?cliente_id={cid}")
    titulos = [t["titulo"] for t in lista]
    assert tirada["titulo"] not in titulos and len(titulos) == len(set(titulos))
    assert len(lista) == antes + 3  # duas recomendações e o envio do comunicado; o checklist já existia
    envio = next(t for t in lista if t["titulo"].startswith("Enviar o comunicado"))
    assert (envio["prazo"], envio["detalhe"]) == ("2027-07-20", "Texto do contador")
