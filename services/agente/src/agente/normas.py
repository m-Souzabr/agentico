"""Ferramentas do agente para consultar a base de normas. Só leitura.

O modelo só pode citar norma que a busca devolveu, na forma pronta de `citacao`; antes de
fechar uma análise, confere as citações com `verificar_citacoes`. A data padrão é a do servidor.
"""

from collections.abc import Callable
from datetime import date
from typing import Any

from banco.normas import CitacaoBloqueada, buscar, verificar_citacoes

from agente.executor import Contexto, Ferramenta

INSTRUCOES_NORMAS = (
    "Cite apenas normas que a ferramenta buscar_normas devolveu, copiando o campo 'citacao'. "
    "Nunca cite de memória. Se a busca não achar nada, diga que a base não tem a norma e não "
    "invente. Antes de concluir, confira as citações com verificar_citacoes."
)

_DATA = {
    "type": "string",
    "description": "Data AAAA-MM-DD em que a norma deve valer. Padrão: hoje.",
}


def _data(argumentos: dict[str, Any], hoje: Callable[[], date]) -> date:
    bruta = argumentos.get("data")
    if bruta is None:
        return hoje()
    if not isinstance(bruta, str):
        raise ValueError("data inválida")
    return date.fromisoformat(bruta)


def ferramentas_de_normas(hoje: Callable[[], date]) -> list[Ferramenta]:
    def _buscar(ctx: Contexto, a: dict[str, Any]) -> dict[str, Any]:
        consulta = a["consulta"]
        if not isinstance(consulta, str) or not consulta.strip() or len(consulta) > 200:
            return {"erro": "consulta deve ser um texto de 1 a 200 caracteres"}
        em = _data(a, hoje)
        achados = buscar(ctx.conexao, consulta, em, limite=5)
        return {
            "data": em.isoformat(),
            "resultados": [
                {
                    "citacao": f"{t.norma}, {t.referencia}",
                    "trecho": t.trecho,
                    "fonte_url": t.fonte_url,
                    "vigencia_inicio": t.vigencia_inicio.isoformat(),
                    "vigencia_fim": t.vigencia_fim.isoformat() if t.vigencia_fim else None,
                }
                for t in achados
            ],
            "aviso": None if achados else "A base não tem nada vigente sobre isso. Não cite norma.",
        }

    def _verificar(ctx: Contexto, a: dict[str, Any]) -> dict[str, Any]:
        citacoes = a["citacoes"]
        if (
            not isinstance(citacoes, list)
            or not citacoes
            or len(citacoes) > 30
            or not all(isinstance(c, str) for c in citacoes)
        ):
            return {"erro": "citacoes deve ser uma lista de 1 a 30 textos"}
        em = _data(a, hoje)
        try:
            verificar_citacoes(ctx.conexao, citacoes, em)
        except CitacaoBloqueada as erro:
            return {"ok": False, "problemas": erro.problemas}
        return {"ok": True, "problemas": []}

    return [
        Ferramenta(
            "buscar_normas",
            "Busca na base de normas da reforma tributária, só entre as vigentes na data. "
            "Devolve a citação pronta, o trecho e a fonte oficial.",
            {
                "properties": {
                    "consulta": {"type": "string", "description": "Palavras-chave em português."},
                    "data": _DATA,
                },
                "required": ["consulta"],
            },
            _buscar,
        ),
        Ferramenta(
            "verificar_citacoes",
            "Confere se cada citação (ex.: 'LC 214/2025, art. 9º') está na base e vigente na data.",
            {
                "properties": {
                    "citacoes": {"type": "array", "items": {"type": "string"}},
                    "data": _DATA,
                },
                "required": ["citacoes"],
            },
            _verificar,
        ),
    ]
