# ruff: noqa: E501
"""Diagnóstico da carteira pelo HTTP. Empresas, números e alíquotas FICTÍCIOS."""

import json
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from banco import abrir_sessao
from banco.autenticacao import Papel, Usuario
from banco.regras import cadastrar_regra, revisar_regra

from api import diagnostico
from tests.conftest import Ambiente

CNPJS = {
    "Serra": "11222333000181",
    "Padaria": "55666777000181",
    "Clinica": "99888777000100",
    "Loja": "12ABC34501DE35",
}


class Cena:
    def __init__(self, amb: Ambiente) -> None:
        self.amb = amb
        self.esc = amb.escritorio("A")
        amb.usuario(self.esc, "joao@x.com", Papel.USUARIO)
        amb.usuario(self.esc, "marcia@x.com", Papel.CONTADOR_RESPONSAVEL)
        self.joao, self.marcia = amb.entrar("joao@x.com"), amb.entrar("marcia@x.com")
        self.ids: dict[str, str] = {}

    def cliente(self, nome: str, regime: str | None) -> str:
        r = self.amb.http.post(
            "/clientes", json={"nome": nome, "cnpj": CNPJS[nome], "regime": regime}, headers=self.joao
        )
        assert r.status_code == 201, r.text
        self.ids[nome] = r.json()["id"]
        return self.ids[nome]

    def sql(self, texto: str, *valores: Any) -> Any:
        with self.amb.banco() as con:
            con.execute("SET ROLE agentico_app")
            with abrir_sessao(con, self.esc):
                linha = con.execute(texto, valores).fetchone()
            con.commit()
        return linha[0] if linha else None

    def meses(
        self, nome: str, n: int = 12, receita: str = "1000", compras: str | None = "600", das: bool = False
    ) -> None:
        imp = self.sql(
            "INSERT INTO importacao (escritorio_id, criado_por, estado, adicionada_em)"
            " SELECT %s, id, 'adicionada', now() FROM usuario WHERE email = 'joao@x.com' RETURNING id", self.esc)  # fmt: skip
        detalhes: dict[str, Any] = {"aproximados": [], "fecha": True}
        if das:
            detalhes["das"] = {"receita": receita, "debitos": {"PIS": "5", "COFINS": "15", "ICMS": "30"}}
        for k in range(n):
            self.sql(
                "INSERT INTO cliente_mes (escritorio_id, cliente_id, competencia, importacao_id, receita, compras, detalhes)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING cliente_id",
                self.esc, self.ids[nome], date(2026, 12 - k, 1), imp, receita, compras, json.dumps(detalhes))  # fmt: skip

    def nota(self, nome: str, total: str, destinatario: str | None, numero: int) -> None:
        doc = self.sql(
            "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho, competencia, hash_sha256, tamanho_bytes)"
            " VALUES (%s, %s, 'n.xml', 'xml', 'k', '2026-12-01', %s, 1) RETURNING id",
            self.esc, self.ids[nome], f"{numero:064x}")  # fmt: skip
        self.sql(
            "INSERT INTO nota_fiscal (escritorio_id, cliente_id, documento_id, chave, modelo, serie, numero, emissao, saida,"
            " emitente, destinatario, situacao, total_nota, importado_por) SELECT %s, %s, %s, %s, '55', '1', '1', '2026-12-10', true,"
            " %s, %s, 'autorizada', %s, id FROM usuario WHERE email = 'joao@x.com' RETURNING id",
            self.esc, self.ids[nome], doc, f"{numero:044d}", CNPJS[nome], destinatario, total)  # fmt: skip

    def regra(self, tributo: str, chave: str, valor: str, ini: date, fim: date | None = None) -> None:
        with self.amb.banco() as con:
            con.execute("SET ROLE agentico_app")
            with abrir_sessao(con, self.esc):
                linha = con.execute("SELECT id FROM usuario WHERE email = 'marcia@x.com'").fetchone()
            assert linha
            u = Usuario(linha[0], self.esc, "marcia@x.com", "Marcia", Papel.CONTADOR_RESPONSAVEL)
            rid = cadastrar_regra(con, u, tributo=tributo, chave=chave, valor=Decimal(valor), unidade="percentual",
                                  norma="Norma fictícia", descricao="d", vigencia_inicio=ini, vigencia_fim=fim)  # fmt: skip
            revisar_regra(con, u, rid)
            con.commit()

    def regras(self) -> None:
        self.regra("CBS", "aliquota", "10", date(2027, 1, 1))
        self.regra("IBS", "aliquota", "5", date(2027, 1, 1))
        self.regra("PIS", "presumido.aliquota", "1", date(2020, 1, 1), date(2026, 12, 31))
        self.regra("COFINS", "presumido.aliquota", "3", date(2020, 1, 1), date(2026, 12, 31))
        self.regra("SIMPLES", "opcao_regular.janela", "1", date(2090, 3, 1), date(2090, 3, 31))

    def post(
        self, caminho: str, corpo: Any = None, quem: dict[str, str] | None = None, status: int = 200
    ) -> dict[str, Any]:
        r = self.amb.http.post(caminho, json=corpo or {}, headers=quem or self.joao)
        assert r.status_code == status, r.text
        return dict(r.json())

    def comecar(self) -> tuple[str, dict[str, Any]]:
        a = self.post("/workflows", {"workflow": "diagnostico"}, status=201)["id"]
        return a, self.post(f"/workflows/{a}/etapas/1/executar", status=202)

    def impacto(self, a: str, **respostas: str) -> dict[str, dict[str, Any]]:
        """Responde, conclui a etapa 2, calcula e devolve o resultado por nome, na ordem sugerida."""
        self.post(f"/workflows/{a}/perguntas/periodo", {"resposta": "2027-07"})
        for nome, resposta in respostas.items():
            self.post(f"/workflows/{a}/perguntas/comprador:{self.ids[nome]}", {"resposta": resposta})
        self.post(f"/workflows/{a}/etapas/2/concluir")
        e3 = self.post(f"/workflows/{a}/etapas/3/executar", status=202)["etapas"][2]
        assert e3["estado"] == "concluida", e3
        return {i["nome"]: i for i in e3["resultado"]["clientes"]}


@pytest.fixture()
def cena(amb: Ambiente) -> Cena:
    amb.config.executar_em_segundo_plano = lambda tarefa: tarefa()
    return Cena(amb)


def test_so_pergunta_o_que_o_cadastro_e_as_notas_nao_mostram(cena: Cena) -> None:
    cena.cliente("Serra", "simples")
    cena.nota("Serra", "300", CNPJS["Loja"], 1)
    cena.nota("Serra", "100", None, 2)
    cena.cliente("Padaria", "simples")
    cena.cliente("Clinica", "presumido")
    cena.cliente("Loja", None)
    a, d = cena.comecar()
    assert d["etapas"][0]["resultado"] == {
        "clientes": 4,
        "regimes": {"presumido": 1, "simples": 2, "nao_informado": 1},
    }
    assert {(p["chave"], p["formato"]) for p in d["perguntas"]} == {
        ("periodo", "mes"),
        (f"comprador:{cena.ids['Padaria']}", "comprador"),
        (f"comprador:{cena.ids['Loja']}", "comprador"),
        (f"regime:{cena.ids['Loja']}", "regime"),
    }
    cena.post(f"/workflows/{a}/etapas/2/concluir", status=409)  # faltam respostas
    cena.post(f"/workflows/{a}/perguntas/comprador:{cena.ids['Loja']}", {"resposta": "talvez"}, status=422)
    # A nota chegou: a pergunta da Padaria some ao reunir de novo.
    cena.nota("Padaria", "50", None, 3)
    d = cena.post(f"/workflows/{a}/etapas/1/executar", status=202)
    assert f"comprador:{cena.ids['Padaria']}" not in {p["chave"] for p in d["perguntas"]}


def test_quem_ganha_quem_perde_quem_decide_e_a_ordem(cena: Cena) -> None:
    cena.regras()
    cena.cliente("Serra", "simples")
    cena.meses("Serra", das=True)
    cena.nota("Serra", "300", CNPJS["Loja"], 1)
    cena.nota("Serra", "100", None, 2)
    cena.cliente("Padaria", "simples")
    cena.meses("Padaria", n=2, das=True)
    cena.cliente("Clinica", "presumido")
    cena.meses("Clinica", n=3, receita="10000", compras="1000")
    cena.cliente("Loja", "real")
    a, _ = cena.comecar()
    r = cena.impacto(a, Padaria="consumidores")
    # Presumido tem o maior valor, mas o prazo dele (07/2027) vem antes; sem valor em jogo e sem estimativa, no fim.
    assert list(r) == ["Clinica", "Serra", "Padaria", "Loja"]
    # Crédito 3600 x 15% = 540; a mais 6000 x (15% - 2%) = 780; um quarto a consumidores: 540 - 195.
    assert (r["Serra"]["situacao"], r["Serra"]["valor"], r["Serra"]["prazo"]) == (
        "decidir",
        "345.00",
        "2090-03-31",
    )
    assert r["Serra"]["confianca"] == "alta" and any("75%" in x for x in r["Serra"]["ressalvas"])
    assert r["Serra"]["memoria"][-1]["descricao"] == "Valor de sair do DAS no semestre"
    # Hoje 60000 x 4% = 2400; CBS e IBS (60000 - 6000) x 15% = 8100.
    assert (r["Clinica"]["situacao"], r["Clinica"]["valor"], r["Clinica"]["confianca"]) == (
        "perde",
        "-5700.00",
        "media",
    )
    assert (r["Padaria"]["situacao"], r["Padaria"]["valor"], r["Padaria"]["confianca"]) == (
        "sem_mudanca",
        "0",
        "baixa",
    )
    assert (r["Loja"]["situacao"], r["Loja"]["valor"], r["Loja"]["motivo"]) == (
        "sem_estimativa",
        None,
        "Falta o balancete",
    )
    etapa = cena.amb.http.get(f"/workflows/{a}", headers=cena.joao).json()["etapas"][2]
    assert {(x["tributo"], x["chave"]) for x in etapa["regras"]} == {
        ("CBS", "aliquota"), ("IBS", "aliquota"), ("PIS", "presumido.aliquota"), ("COFINS", "presumido.aliquota")}  # fmt: skip


def test_sem_regra_revisada_ou_sem_dado_diz_o_que_falta(cena: Cena) -> None:
    for nome, regime in (("Serra", "simples"), ("Padaria", "simples"), ("Clinica", "presumido")):
        cena.cliente(nome, regime)
    cena.meses("Serra")
    cena.meses("Padaria", das=True)
    cena.meses("Clinica")
    a, _ = cena.comecar()
    r = cena.impacto(a, Serra="empresas", Padaria="nao_sei")
    assert {i["situacao"] for i in r.values()} == {"sem_estimativa"}
    assert "PGDAS-D" in r["Serra"]["motivo"] and r["Serra"]["prazo"] is None
    assert "quem compra" in r["Padaria"]["motivo"]
    assert "CBS aliquota em 07/2027" in r["Clinica"]["motivo"]


def test_falha_em_um_cliente_nao_interrompe_os_demais(cena: Cena, monkeypatch: pytest.MonkeyPatch) -> None:
    cena.regras()
    for nome in ("Clinica", "Loja"):
        cena.cliente(nome, "presumido")
        cena.meses(nome)
    original = diagnostico._Calculo._estimar

    def quebra(self: Any, c: Any, regime: Any) -> Any:
        if c.nome == "Loja":
            self.con.execute("SELECT 1 / 0")  # erro de banco: precisa voltar só o que é deste cliente
        return original(self, c, regime)

    monkeypatch.setattr(diagnostico._Calculo, "_estimar", quebra)
    a, _ = cena.comecar()
    r = cena.impacto(a)
    assert (r["Loja"]["situacao"], r["Clinica"]["situacao"]) == ("falhou", "perde")


def test_ordem_do_contador_aprovada_vale_na_carteira(cena: Cena) -> None:
    cena.regras()
    for nome in ("Clinica", "Loja"):
        cena.cliente(nome, "presumido")
        cena.meses(nome, receita="2000" if nome == "Clinica" else "1000")
    a, _ = cena.comecar()
    clinica, loja = cena.ids["Clinica"], cena.ids["Loja"]
    cena.post(f"/workflows/{a}/ordem", {"ordem": [loja, clinica]}, status=409)  # ainda sem impacto
    assert list(cena.impacto(a)) == ["Clinica", "Loja"]
    for errada in ([loja], [loja, loja], [loja, str(uuid.uuid4())], "x"):
        cena.post(f"/workflows/{a}/ordem", {"ordem": errada}, status=422)
    cena.post(f"/workflows/{a}/ordem", {"ordem": [loja, clinica]})

    def na_carteira() -> Any:
        return cena.amb.http.get("/carteira/prioridades", headers=cena.joao).json()["prioridades"]

    assert na_carteira() is None  # só vale depois de aprovada
    cena.post(f"/workflows/{a}/aprovar", status=403)  # só o contador responsável
    cena.post(f"/workflows/{a}/aprovar", quem=cena.marcia)
    assert [c["cliente_id"] for c in na_carteira()["clientes"]] == [loja, clinica]
    assert set(na_carteira()["clientes"][0]) == {"cliente_id", "situacao", "valor", "prazo", "motivo"}
    cena.post(f"/workflows/{a}/ordem", {"ordem": None}, status=409)  # aprovado não muda
    cena.post(f"/workflows/{a}/desfazer", {"motivo": "rever"}, quem=cena.marcia)
    assert na_carteira() is None

    # Resposta nova depois do cálculo: o impacto precisa ser refeito. A ordem dele continua, a carteira é a mesma.
    d = cena.post(f"/workflows/{a}/perguntas/periodo", {"resposta": "2028-01"})
    assert [e["estado"] for e in d["etapas"]] == ["concluida", "concluida", "pendente", "pendente"]
    d = cena.post(f"/workflows/{a}/etapas/3/executar", status=202)
    assert d["etapas"][3]["resultado"] == {"ordem": [loja, clinica]}
    # Entrou cliente novo: volta a ordem sugerida.
    cena.cliente("Serra", "presumido")
    d = cena.post(f"/workflows/{a}/etapas/3/executar", status=202)
    assert d["etapas"][3]["resultado"] == {}


def test_outro_escritorio_nao_ve_nem_muda(cena: Cena) -> None:
    cena.cliente("Clinica", "presumido")
    a, _ = cena.comecar()
    outro = cena.amb.escritorio("B")
    cena.amb.usuario(outro, "bia@y.com", Papel.CONTADOR_RESPONSAVEL)
    bia = cena.amb.entrar("bia@y.com")
    cena.post(f"/workflows/{a}/ordem", {"ordem": None}, quem=bia, status=404)
    r = cena.post("/workflows", {"workflow": "diagnostico"}, quem=bia, status=201)
    d = cena.post(f"/workflows/{r['id']}/etapas/1/executar", quem=bia, status=202)
    assert d["etapas"][0]["estado"] == "aguardando_dados"  # a carteira dela está vazia
