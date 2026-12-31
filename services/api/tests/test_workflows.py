# ruff: noqa: E501
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from banco import abrir_sessao
from banco import workflows as wf
from banco.autenticacao import Papel

from tests.conftest import Ambiente


class Cena:
    def __init__(self, amb: Ambiente) -> None:
        self.amb = amb
        self.esc = amb.escritorio("A")
        amb.usuario(self.esc, "joao@x.com", Papel.USUARIO)
        amb.usuario(self.esc, "marcia@x.com", Papel.CONTADOR_RESPONSAVEL)
        self.joao = amb.entrar("joao@x.com")
        self.marcia = amb.entrar("marcia@x.com")
        r = amb.http.post(
            "/clientes",
            json={"nome": "Padaria", "cnpj": "11222333000181", "regime": "simples"},
            headers=self.joao,
        )
        self.cliente = r.json()["id"]

    def dados(self) -> None:
        with self.amb.banco() as con:
            con.execute("SET ROLE agentico_app")
            with abrir_sessao(con, self.esc, uuid.UUID(self.cliente)):
                doc = con.execute(
                    "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho, competencia,"
                    " hash_sha256, tamanho_bytes) VALUES (%s, %s, 'b.xlsx', 'balancete', 'k', '2027-02-01',"
                    " %s, 1) RETURNING id",
                    (self.esc, self.cliente, "a" * 64),
                ).fetchone()
                xml = con.execute(
                    "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho, competencia,"
                    " hash_sha256, tamanho_bytes) VALUES (%s, %s, 'n.xml', 'xml', 'k', '2027-02-01',"
                    " %s, 1) RETURNING id",
                    (self.esc, self.cliente, "b" * 64),
                ).fetchone()
                assert doc and xml
                con.execute(
                    "INSERT INTO nota_fiscal (escritorio_id, cliente_id, documento_id, chave, modelo,"
                    " serie, numero, emissao, situacao, importado_por) SELECT %s, %s, %s, %s, '55', '1',"
                    " '10', '2027-02-10', 'autorizada', id FROM usuario WHERE email = 'joao@x.com'",
                    (self.esc, self.cliente, xml[0], "1" * 44),
                )
            con.commit()

    def comecar(self, workflow: str = "simulacao") -> str:
        r = self.amb.http.post(
            "/workflows", json={"workflow": workflow, "cliente_id": self.cliente}, headers=self.joao
        )
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    def ver(self, andamento: str, quem: dict[str, str] | None = None) -> dict[str, Any]:
        r = self.amb.http.get(f"/workflows/{andamento}", headers=quem or self.joao)
        assert r.status_code == 200, r.text
        return dict(r.json())

    def rodar(self, andamento: str, numero: int) -> dict[str, Any]:
        r = self.amb.http.post(f"/workflows/{andamento}/etapas/{numero}/executar", headers=self.joao)
        assert r.status_code == 202, r.text
        return dict(r.json())


@pytest.fixture()
def cena(amb: Ambiente, monkeypatch: pytest.MonkeyPatch) -> Cena:
    amb.config.executar_em_segundo_plano = lambda tarefa: tarefa()  # nos testes, a tarefa roda na hora
    monkeypatch.setitem(
        wf._EXECUTORES,
        ("simulacao", 2),
        lambda ctx: wf.Resultado(
            dados={"ok": True},
            arquivos=[{"nome": "b.xlsx"}],
            regras=[{"tributo": "CBS", "chave": "aliquota", "versao": "r1"}],
        ),
    )
    monkeypatch.delitem(wf._AO_APROVAR, "simulacao")  # o que a aprovação produz está em test_etapas
    return Cena(amb)


def _pronta_para_aprovar(cena: Cena) -> str:
    cena.dados()
    a = cena.comecar()
    cena.amb.http.post(
        f"/workflows/{a}/perguntas/periodo", json={"resposta": "2027-07"}, headers=cena.joao
    )
    cena.rodar(a, 1)
    cena.rodar(a, 2)
    r = cena.amb.http.post(f"/workflows/{a}/etapas/3/concluir", json={"nota": "ok"}, headers=cena.marcia)
    assert r.status_code == 200, r.text
    return a


def test_exige_login(amb: Ambiente) -> None:
    assert amb.http.get("/workflows").status_code == 401
    assert amb.http.post("/workflows", json={}).status_code in (401, 403)


def test_lista_os_quatro_workflows_e_o_que_esta_em_andamento(cena: Cena) -> None:
    r = cena.amb.http.get("/workflows", headers=cena.joao).json()
    assert [w["id"] for w in r["catalogo"]] == [
        "simulacao",
        "revisao_notas",
        "conferencia",
        "plano_acao",
    ]
    sim = next(w for w in r["catalogo"] if w["id"] == "simulacao")
    assert sim["por_cliente"] and [(e["numero"], e["quem"]) for e in sim["etapas"]] == [
        (1, "agente"), (2, "agente"), (3, "contador"), (4, "contador")
    ]  # fmt: skip
    assert r["andamentos"] == []
    a = cena.comecar()
    (item,) = cena.amb.http.get("/workflows", headers=cena.joao).json()["andamentos"]
    assert (item["id"], item["workflow"], item["cliente_nome"], item["situacao"], item["etapa_atual"]) == (
        a, "simulacao", "Padaria", "em_andamento", 1
    )  # fmt: skip
    de_novo = cena.amb.http.post(
        "/workflows", json={"workflow": "simulacao", "cliente_id": cena.cliente}, headers=cena.joao
    )
    assert de_novo.status_code == 200 and de_novo.json() == {"id": a, "novo": False}  # retoma, não duplica


def test_erros_de_comeco_tem_mensagem(cena: Cena) -> None:
    h = cena.joao
    r = cena.amb.http.post("/workflows", json={"workflow": "simulacao"}, headers=h)
    assert (r.status_code, r.json()["detail"]) == (422, "Escolha o cliente")
    r = cena.amb.http.post("/workflows", json={"workflow": "x"}, headers=h)
    assert (r.status_code, r.json()["detail"]) == (422, "Workflow desconhecido")
    r = cena.amb.http.post("/workflows", json={"workflow": "simulacao", "cliente_id": "nao"}, headers=h)
    assert r.status_code == 422
    r = cena.amb.http.post(
        "/workflows", json={"workflow": "simulacao", "cliente_id": str(uuid.uuid4())}, headers=h
    )
    assert (r.status_code, r.json()["detail"]) == (422, "Cliente não encontrado")


def test_etapa_do_agente_roda_em_segundo_plano_e_mostra_de_onde_veio(cena: Cena) -> None:
    cena.dados()
    a = cena.comecar()
    cena.amb.http.post(
        f"/workflows/{a}/perguntas/periodo", json={"resposta": "2027-07"}, headers=cena.joao
    )
    r = cena.rodar(a, 1)  # no ar, a resposta vem antes de a tarefa terminar; aqui ela já terminou
    e1 = r["etapas"][0]
    assert e1["estado"] == "concluida" and {x["nome"] for x in e1["arquivos"]} == {"b.xlsx"}
    e2 = cena.rodar(a, 2)["etapas"][1]
    assert e2["estado"] == "concluida" and e2["regras"] == [
        {"tributo": "CBS", "chave": "aliquota", "versao": "r1"}
    ]
    assert e2["arquivos"] == [{"nome": "b.xlsx"}]  # arquivos e versão da tabela fiscal de cada etapa


def test_agente_so_pergunta_o_que_nao_achou(cena: Cena) -> None:
    a = cena.comecar()
    cena.rodar(a, 1)
    d = cena.ver(a)
    assert d["etapas"][0]["estado"] == "aguardando_dados"
    assert d["etapas"][0]["resultado"]["pendencias"] == [
        "Envie o balancete na página do cliente",
        "Importe os XML das notas na página do cliente",
        "Responda: Primeiro mês do semestre analisado",
    ]
    assert [p["chave"] for p in d["perguntas"]] == [
        "periodo"
    ]  # o regime já está no cadastro: não pergunta


def test_etapa_sem_executor_diz_qual_tarefa_entrega(cena: Cena) -> None:
    cena.dados()
    a = cena.comecar("conferencia")
    cena.amb.http.post(
        f"/workflows/{a}/perguntas/competencia", json={"resposta": "2027-02"}, headers=cena.joao
    )
    cena.rodar(a, 1)
    r = cena.amb.http.post(f"/workflows/{a}/etapas/2/executar", headers=cena.joao)
    assert r.status_code == 202
    e2 = r.json()["etapas"][1]
    assert (e2["estado"], e2["erro"]) == ("indisponivel", "Esta etapa entra com a tarefa #56")


def test_respostas_com_formato_errado_voltam_com_a_mensagem(cena: Cena) -> None:
    a = cena.comecar("conferencia")
    cena.rodar(a, 1)
    r = cena.amb.http.post(
        f"/workflows/{a}/perguntas/competencia", json={"resposta": "03/2027"}, headers=cena.joao
    )
    assert (r.status_code, r.json()["detail"]) == (422, "Informe o mês no formato AAAA-MM")
    r = cena.amb.http.post(f"/workflows/{a}/perguntas/competencia", json={"resposta": 5}, headers=cena.joao)
    assert r.status_code == 422


def test_salvar_e_sair_e_retomar(cena: Cena) -> None:
    a = cena.comecar()
    r = cena.amb.http.post(
        f"/workflows/{a}/salvar",
        json={"anotacoes": "Voltar depois", "premissas": {"cenario": "base"}},
        headers=cena.joao,
    )
    assert r.status_code == 200 and r.json()["anotacoes"] == "Voltar depois"
    d = cena.ver(a, cena.marcia)  # outra pessoa do escritório retoma
    assert (d["anotacoes"], d["premissas"]) == ("Voltar depois", {"cenario": "base"})
    r = cena.amb.http.post(f"/workflows/{a}/salvar", json={"premissas": [1]}, headers=cena.joao)
    assert r.status_code == 422


def test_aprovacao_bloqueada_mostra_o_motivo_e_so_o_contador_aprova(cena: Cena) -> None:
    a = cena.comecar()
    r = cena.amb.http.post(f"/workflows/{a}/aprovar", headers=cena.marcia)
    assert (
        r.status_code == 409
        and "A etapa 1 (Reunir os arquivos do cliente) ainda não foi concluída" in r.json()["detail"]
    )
    assert cena.ver(a, cena.marcia)["motivos_bloqueio"]


def test_fluxo_completo_ate_a_aprovacao_com_registro(cena: Cena) -> None:
    a = _pronta_para_aprovar(cena)
    d = cena.ver(a, cena.joao)
    assert d["motivos_bloqueio"] == [] and d["pode_aprovar"] is False  # pronto, mas quem vê não aprova
    r = cena.amb.http.post(f"/workflows/{a}/aprovar", headers=cena.joao)
    assert r.status_code == 403
    pendentes = cena.amb.http.get("/workflows", headers=cena.marcia).json()["andamentos"]
    assert [(p["id"], p["situacao"]) for p in pendentes] == [
        (a, "aguardando_aprovacao")
    ]  # aparece na Carteira
    r = cena.amb.http.post(f"/workflows/{a}/aprovar", headers=cena.marcia)
    assert r.status_code == 200
    d = r.json()
    assert d["situacao"] == "aprovado" and d["etapas"][3]["concluida_por"] == "marcia@x.com"
    assert [(x["decisao"], x["usuario"]) for x in d["decisoes"]] == [("aprovado", "marcia@x.com")]
    assert d["decisoes"][0]["criado_em"]


def test_devolver_e_desfazer_pedem_texto(cena: Cena) -> None:
    a = _pronta_para_aprovar(cena)
    m = cena.marcia
    r = cena.amb.http.post(f"/workflows/{a}/devolver", json={"comentario": " "}, headers=m)
    assert (r.status_code, r.json()["detail"]) == (422, "Escreva o que precisa ser ajustado")
    r = cena.amb.http.post(f"/workflows/{a}/devolver", json={"comentario": "Refazer a receita"}, headers=m)
    d = r.json()
    assert r.status_code == 200 and d["etapas"][2]["estado"] == "pendente"
    assert [(x["decisao"], x["comentario"]) for x in d["decisoes"]] == [("devolvido", "Refazer a receita")]
    cena.amb.http.post(f"/workflows/{a}/etapas/3/concluir", json={}, headers=m)
    cena.amb.http.post(f"/workflows/{a}/aprovar", headers=m)
    r = cena.amb.http.post(f"/workflows/{a}/desfazer", json={"motivo": ""}, headers=m)
    assert (r.status_code, r.json()["detail"]) == (422, "Escreva o motivo")
    r = cena.amb.http.post(f"/workflows/{a}/desfazer", json={"motivo": "Chegou balancete novo"}, headers=m)
    assert r.status_code == 200 and r.json()["situacao"] == "aguardando_aprovacao"
    assert [x["decisao"] for x in r.json()["decisoes"]] == ["devolvido", "aprovado", "desfeito"]
    assert (
        cena.amb.http.post(f"/workflows/{a}/desfazer", json={"motivo": "x"}, headers=cena.joao).status_code
        == 403
    )


def test_mudar_premissa_depois_de_aprovado_pede_nova_aprovacao(cena: Cena) -> None:
    a = _pronta_para_aprovar(cena)
    cena.amb.http.post(f"/workflows/{a}/aprovar", headers=cena.marcia)
    r = cena.amb.http.post(
        f"/workflows/{a}/salvar", json={"premissas": {"cenario": "otimista"}}, headers=cena.joao
    )
    d = r.json()
    assert d["estado"] == "em_andamento" and d["versao_premissas"] == 2
    assert [x["decisao"] for x in d["decisoes"]] == ["aprovado", "invalidado"]
    assert d["decisoes"][1]["usuario"] == "joao@x.com"


def test_tarefa_interrompida_e_retomada_quando_o_escritorio_abre_o_app(cena: Cena) -> None:
    cena.dados()
    a = cena.comecar()
    cena.amb.http.post(f"/workflows/{a}/perguntas/periodo", json={"resposta": "2027-07"}, headers=cena.joao)
    cena.rodar(a, 1)
    cena.amb.config.executar_em_segundo_plano = lambda tarefa: None  # o servidor cai antes de rodar
    r = cena.amb.http.post(f"/workflows/{a}/etapas/2/executar", headers=cena.joao)
    assert r.json()["etapas"][1]["estado"] == "em_execucao"
    with cena.amb.banco() as con:  # passou o prazo da reserva
        con.execute("UPDATE workflow_etapa SET reservada_ate = now() - interval '1 minute' WHERE numero = 2")
        con.commit()
    cena.amb.config.executar_em_segundo_plano = lambda tarefa: tarefa()  # o servidor volta
    d = cena.ver(a)  # basta abrir o andamento (ou a lista) para a etapa ser retomada
    assert d["etapas"][1]["estado"] == "concluida"


def test_outro_escritorio_nao_ve_nem_mexe(cena: Cena) -> None:
    a = cena.comecar()
    outro = cena.amb.escritorio("B")
    cena.amb.usuario(outro, "bia@y.com", Papel.CONTADOR_RESPONSAVEL)
    h = cena.amb.entrar("bia@y.com")
    assert cena.amb.http.get("/workflows", headers=h).json()["andamentos"] == []
    chamadas: list[Callable[[], object]] = [
        lambda: cena.amb.http.get(f"/workflows/{a}", headers=h),
        lambda: cena.amb.http.post(f"/workflows/{a}/aprovar", headers=h),
        lambda: cena.amb.http.post(f"/workflows/{a}/salvar", json={"anotacoes": "x"}, headers=h),
        lambda: cena.amb.http.post(f"/workflows/{a}/etapas/1/executar", headers=h),
        lambda: cena.amb.http.post(f"/workflows/{a}/devolver", json={"comentario": "x"}, headers=h),
    ]
    for chamada in chamadas:
        r = chamada()
        assert r.status_code == 404  # type: ignore[attr-defined]
    assert (
        cena.amb.http.post(
            "/workflows", json={"workflow": "simulacao", "cliente_id": cena.cliente}, headers=h
        ).status_code
        == 422
    )
