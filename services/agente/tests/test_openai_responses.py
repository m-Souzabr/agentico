import json
from types import SimpleNamespace
from typing import Any

from agente.openai_responses import OpenAIResponses


class _Item:
    def __init__(self, **dados: Any) -> None:
        self._dados = dados

    def model_dump(self, exclude_none: bool = True) -> dict[str, Any]:
        return dict(self._dados)


class _ClienteFalso:
    def __init__(self, saida: list[_Item]) -> None:
        self.recebido: dict[str, Any] = {}
        self._saida = saida
        self.responses = SimpleNamespace(create=self._criar)

    def _criar(self, **kw: Any) -> Any:
        self.recebido = kw
        return SimpleNamespace(
            output=self._saida, usage=SimpleNamespace(input_tokens=11, output_tokens=7)
        )


def test_envia_sem_guardar_na_openai_e_le_chamada_de_ferramenta() -> None:
    cliente = _ClienteFalso([
        _Item(type="function_call", call_id="c1", name="f", arguments=json.dumps({"a": 1})),
        _Item(type="message", content=[{"type": "output_text", "text": "oi"}]),
    ])  # fmt: skip
    r = OpenAIResponses(cliente).responder(
        modelo="m", instrucoes="i", entrada=[], ferramentas=[], max_tokens_saida=10
    )
    assert cliente.recebido["store"] is False
    assert "reasoning.encrypted_content" in cliente.recebido["include"]
    assert cliente.recebido["parallel_tool_calls"] is False
    assert [(c.id, c.nome, c.argumentos) for c in r.chamadas] == [("c1", "f", {"a": 1})]
    assert (r.texto, r.tokens_entrada, r.tokens_saida) == ("oi", 11, 7)
    assert len(r.itens) == 2


def test_argumentos_que_nao_sao_json_viram_chamada_invalida() -> None:
    cliente = _ClienteFalso([_Item(type="function_call", call_id="c9", name="f", arguments="{x")])
    r = OpenAIResponses(cliente).responder(
        modelo="m", instrucoes="i", entrada=[], ferramentas=[], max_tokens_saida=10
    )
    assert r.chamadas == [] and r.chamadas_invalidas == ["c9"]
