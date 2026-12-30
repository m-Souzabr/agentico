"""Adaptador da Responses API da OpenAI.

Nada fica guardado no servidor da OpenAI (`store=False`): o histórico mora no banco do app.
Itens de raciocínio voltam criptografados para a próxima chamada.
"""

import json
from typing import Any

from agente.modelo import ChamadaFerramenta, RespostaModelo


class OpenAIResponses:
    def __init__(self, cliente: Any = None) -> None:
        if cliente is None:
            from openai import OpenAI

            cliente = OpenAI()  # lê OPENAI_API_KEY do ambiente
        self._cliente = cliente

    def responder(
        self,
        *,
        modelo: str,
        instrucoes: str,
        entrada: list[dict[str, Any]],
        ferramentas: list[dict[str, Any]],
        max_tokens_saida: int,
    ) -> RespostaModelo:
        resposta = self._cliente.responses.create(
            model=modelo,
            instructions=instrucoes,
            input=entrada,
            tools=ferramentas,
            store=False,
            include=["reasoning.encrypted_content"],
            max_output_tokens=max_tokens_saida,
            parallel_tool_calls=False,
        )
        itens: list[dict[str, Any]] = []
        chamadas: list[ChamadaFerramenta] = []
        invalidas: list[str] = []
        textos: list[str] = []
        for item in resposta.output:
            bruto = item.model_dump(exclude_none=True)
            itens.append(bruto)
            if bruto.get("type") == "function_call":
                try:
                    argumentos = json.loads(bruto.get("arguments") or "{}")
                    if not isinstance(argumentos, dict):
                        raise ValueError("argumentos não são um objeto")
                except ValueError:
                    invalidas.append(bruto["call_id"])
                    continue
                chamadas.append(ChamadaFerramenta(bruto["call_id"], bruto["name"], argumentos))
            elif bruto.get("type") == "message":
                for parte in bruto.get("content", []):
                    if parte.get("type") == "output_text":
                        textos.append(parte.get("text", ""))
        uso = resposta.usage
        return RespostaModelo(
            itens=itens,
            texto="".join(textos) or None,
            chamadas=chamadas,
            tokens_entrada=int(uso.input_tokens) if uso else 0,
            tokens_saida=int(uso.output_tokens) if uso else 0,
            chamadas_invalidas=invalidas,
        )
