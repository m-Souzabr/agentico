"""Assistente pelo HTTP, com modelo de mentira. Norma, regra e números FICTÍCIOS."""

import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from agente.modelo import ChamadaFerramenta, Precos, RespostaModelo
from banco.normas import cadastrar_dispositivo, cadastrar_norma

from api.configuracao import Assistente
from tests.cena_fiscal import Cena
from tests.conftest import Ambiente


class ModeloDeMentira:
    def __init__(self, *respostas: RespostaModelo) -> None:
        self.respostas = list(respostas)
        self.entradas: list[list[dict[str, Any]]] = []
        self.ferramentas: set[str] = set()

    def responder(self, **kw: Any) -> RespostaModelo:
        self.entradas.append(json.loads(json.dumps(kw["entrada"])))
        self.ferramentas = {f["name"] for f in kw["ferramentas"]}
        if not self.respostas:
            raise RuntimeError("fora do ar")
        return self.respostas.pop(0)


def _chama(nome: str, **args: Any) -> RespostaModelo:
    item = {"type": "function_call", "call_id": nome, "name": nome, "arguments": json.dumps(args)}
    return RespostaModelo([item], None, [ChamadaFerramenta(nome, nome, args)], 100, 50)


def _fala(**partes: Any) -> RespostaModelo:
    texto = json.dumps({"fundamentacao": [], "exemplo": None, "alertas": [], **partes})
    return RespostaModelo([{"type": "message", "role": "assistant", "content": []}], texto, [], 100, 50)


Ligar = Callable[..., ModeloDeMentira]


@pytest.fixture()
def cena(amb: Ambiente) -> Cena:
    return Cena(amb)


@pytest.fixture()
def ligar(cena: Cena) -> Ligar:
    def _ligar(*respostas: RespostaModelo, teto: str = "10") -> ModeloDeMentira:
        m = ModeloDeMentira(*respostas)
        cena.amb.config.assistente = Assistente(m, "teste", Precos(Decimal(1), Decimal(1)), Decimal(teto))
        return m

    return _ligar


def _perguntar(cena: Cena, texto: str, cliente: str | None = None) -> dict[str, Any]:
    id_ = cena.post("/assistente", {"pergunta": texto, "cliente_id": cliente}, status=202)["id"]
    return dict(cena.get(f"/assistente/{id_}"))


def test_sem_configurar_diz_o_que_falta(cena: Cena) -> None:
    r = cena.get("/assistente")
    assert "falta configurar" in r["indisponivel"] and (r["normas"], r["perguntas"]) == (0, [])
    cena.post("/assistente", {"pergunta": "oi"}, status=409)


def test_pergunta_geral_com_fonte_conferida(cena: Cena, ligar: Ligar) -> None:
    with cena.amb.banco() as con:
        fonte: dict[str, Any] = {
            "fonte_url": "https://exemplo.gov.br/t", "vigencia_inicio": date(2026, 1, 1),
        }  # fmt: skip
        n = cadastrar_norma(con, tipo="TESTE", numero="10", ano=2025, ementa="e", **fonte)
        cadastrar_dispositivo(
            con, n, referencia="Art. 9º", texto="Biscoito fictício paga menos.", **fonte
        )
        con.commit()
    cena.regras()
    m = ligar(
        _chama("buscar_normas", consulta="como fica o biscoito?"),
        _chama("consultar_regras_fiscais"),
        _fala(resposta="Paga CBS de 10%, e não 26%.", alertas=["Depende do contrato."],
              fundamentacao=[{"citacao": "TESTE 10/2025, Art. 9º", "explicacao": "Trata de biscoito."},
                             {"citacao": "LC 999/2025, art. 1º", "explicacao": "x"}]),
    )  # fmt: skip
    r = _perguntar(cena, "Como fica o biscoito? CPF 529.982.247-25")
    assert r["estado"] == "concluida" and "529.982" not in r["pergunta"]
    assert r["resposta"]["resposta"] == "Paga CBS de 10%, e não [valor não conferido]."
    (f,) = r["resposta"]["fundamentacao"]
    assert f["texto"] == "Biscoito fictício paga menos." and not r["resposta"]["sem_fonte"]
    assert "Depende do contrato." in r["resposta"]["alertas"] and len(r["resposta"]["alertas"]) == 3
    assert "consultar_cliente" not in m.ferramentas
    assert [p["estado"] for p in cena.get("/assistente")["perguntas"]] == ["concluida"]


def test_pergunta_sobre_cliente_usa_a_conta_do_motor_e_nao_manda_o_nome(cena: Cena, ligar: Ligar) -> None:
    cena.regras()
    cid = cena.cliente("Clinica", "presumido")
    cena.meses("Clinica", n=3, receita="10000", compras="1000")
    m = ligar(_chama("consultar_cliente"), _fala(resposta="Pagaria R$ 5.700,00 a mais."))
    r = _perguntar(cena, "Quanto muda?", cid)
    assert r["resposta"]["resposta"] == "Pagaria R$ 5.700,00 a mais." and r["resposta"]["sem_fonte"]
    enviado = json.dumps(m.entradas[-1], ensure_ascii=False)
    assert "5700.00" in enviado and "Clinica" not in enviado and cid not in enviado


def test_queda_e_teto_de_gasto_viram_mensagem(cena: Cena, ligar: Ligar) -> None:
    ligar()
    assert _perguntar(cena, "oi")["erro"].startswith("Não foi possível responder")
    ligar(_chama("consultar_regras_fiscais"), teto="0.0001")
    r = _perguntar(cena, "oi")
    assert r["estado"] == "interrompida_por_custo" and "limite de gasto" in r["erro"]
    assert r["resposta"] is None


def test_outro_escritorio_nao_ve_a_conversa(cena: Cena, ligar: Ligar) -> None:
    ligar(_fala(resposta="Sim."))
    r = _perguntar(cena, "oi")
    cid = cena.cliente("Serra", "simples")
    outro = cena.amb.escritorio("B")
    cena.amb.usuario(outro, "bia@y.com")
    bia = cena.amb.entrar("bia@y.com")
    cena.get(f"/assistente/{r['id']}", quem=bia, status=404)
    assert cena.get("/assistente", quem=bia)["perguntas"] == []
    cena.post("/assistente", {"pergunta": "oi", "cliente_id": cid}, quem=bia, status=404)
    cena.post("/assistente", {"pergunta": ""}, status=422)
