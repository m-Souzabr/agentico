"""Assistente tributário: pergunta em linguagem natural, resposta em partes e com fonte.

O modelo escreve; o servidor confere antes de mostrar:
- citação só aparece se está na base de normas e vale na data, com o texto e o endereço oficial;
- valor em reais ou percentual que não veio de uma ferramenta nem da pergunta é retirado do texto;
- resposta sem nenhuma citação conferida sai marcada como sem fonte.
"""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

import psycopg
from banco.normas import CitacaoBloqueada, dispositivo_citado, verificar_citacoes

from agente.normas import INSTRUCOES_NORMAS

WORKFLOW = "assistente"
NAO_CONFERIDO = "[valor não conferido]"

INSTRUCOES = f"""Você ajuda contadores brasileiros com a reforma tributária do consumo (CBS, IBS, \
Imposto Seletivo e a transição de PIS, Cofins, ICMS e ISS). Quem pergunta é contador: seja direto \
e use português simples.

Antes de responder, busque as normas. {INSTRUCOES_NORMAS}
Alíquota, prazo, percentual e valor só podem vir das ferramentas ou da pergunta. Nunca use número \
de memória nem faça conta: o cálculo é do motor do app.
Se houver um cliente na conversa, consulte os dados dele antes de responder. Não invente dado que \
falta; diga o que falta.
Aponte sempre que o caso depender de análise individual (atividade, contrato, regime específico, \
benefício, operação interestadual).

Responda só com um objeto JSON, sem texto em volta, com estas chaves:
"resposta": texto objetivo, de até três parágrafos curtos;
"fundamentacao": lista de {{"citacao": igual à da ferramenta, "explicacao": por que se aplica}};
"exemplo": um exemplo prático curto, ou null;
"alertas": lista de situações que mudam a resposta ou exigem análise individual."""


@dataclass(frozen=True)
class Fundamento:
    citacao: str
    explicacao: str
    texto: str
    fonte_url: str


@dataclass(frozen=True)
class Resposta:
    resposta: str
    fundamentacao: list[Fundamento] = field(default_factory=list)
    exemplo: str | None = None
    alertas: list[str] = field(default_factory=list)
    sem_fonte: bool = True


def _objeto(texto: str) -> dict[str, Any] | None:
    inicio, fim = texto.find("{"), texto.rfind("}")
    try:
        dados = json.loads(texto[inicio : fim + 1])
    except ValueError:
        return None
    return dados if isinstance(dados, dict) and isinstance(dados.get("resposta"), str) else None


def _textos(valor: Any) -> list[str]:
    if not isinstance(valor, list):
        return []
    return [v.strip() for v in valor if isinstance(v, str) and v.strip()][:10]


_N = r"(\d[\d.,]*\d|\d)"
_FISCAL = re.compile(
    rf"R\$\s*{_N}(?:\s*(mil|milh(?:ão|ões)|bilh(?:ão|ões))\b)?|{_N}\s*(?:%|por cento)",
    re.IGNORECASE,
)
_ESCALA = {"mil": 10**3, "milhão": 10**6, "milhões": 10**6, "bilhão": 10**9, "bilhões": 10**9}


def _leituras(m: re.Match[str]) -> set[Decimal]:
    """O número lido à brasileira (1.234,56) e com ponto decimal (1234.56)."""
    numero, escala = m[1] or m[3], _ESCALA.get((m[2] or "").lower(), 1)
    saida = set()
    for texto in (numero.replace(".", "").replace(",", "."), numero.replace(",", "")):
        try:
            saida.add((Decimal(texto) * escala).normalize())
        except InvalidOperation:
            continue
    return saida


def _valores(dado: Any) -> set[Decimal]:
    """Valores de uma saída de ferramenta: o app manda todo número fiscal como texto."""
    if isinstance(dado, dict):
        return {v for x in dado.values() for v in _valores(x)}
    if isinstance(dado, list):
        return {v for x in dado for v in _valores(x)}
    if not isinstance(dado, str):
        return set()
    try:
        return {abs(Decimal(dado)).normalize()}
    except InvalidOperation:
        return _no_texto(dado)


def _no_texto(texto: str) -> set[Decimal]:
    """Só o que está escrito como dinheiro ou percentual: número de artigo não vale."""
    return {v for m in _FISCAL.finditer(texto) for v in _leituras(m)}


def _da_ferramenta(saida: str) -> set[Decimal]:
    try:
        return _valores(json.loads(saida))
    except ValueError:
        return _no_texto(saida)


def _conferir_numeros(texto: str, conhecidos: set[Decimal]) -> tuple[str, bool]:
    tirou = False

    def trocar(m: re.Match[str]) -> str:
        nonlocal tirou
        lidos = _leituras(m)
        if m[3]:  # fração e percentual são o mesmo número: 0.10 e 10%
            lidos |= {(v / 100).normalize() for v in lidos}
        if lidos & conhecidos:
            return m[0]
        tirou = True
        return NAO_CONFERIDO

    return _FISCAL.sub(trocar, texto), tirou


def interpretar(
    con: psycopg.Connection, texto: str, eventos: Iterable[tuple[str, dict[str, Any]]], em: date
) -> Resposta:
    """Transforma a saída do modelo no que a tela mostra, depois de conferir fonte e número."""
    dados = _objeto(texto)
    alertas: list[str] = []
    if dados is None:
        dados = {"resposta": texto.strip()}
        alertas.append("A resposta veio fora do formato combinado. Confira com mais cuidado.")

    fundamentos: list[Fundamento] = []
    recusadas = 0
    citadas = dados.get("fundamentacao")
    for item in citadas[:20] if isinstance(citadas, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("citacao"), str):
            continue
        citacao = item["citacao"]
        try:
            verificar_citacoes(con, [citacao], em)
        except CitacaoBloqueada:
            recusadas += 1
            continue
        fundamentos.append(
            Fundamento(
                citacao, str(item.get("explicacao") or ""), *dispositivo_citado(con, citacao)
            )
        )
    if recusadas:
        alertas.append(
            f"{recusadas} {'citação retirada' if recusadas == 1 else 'citações retiradas'}:"
            " não está na base de normas ou não vale na data."
        )

    conhecidos: set[Decimal] = set()
    for tipo, conteudo in eventos:
        if tipo == "mensagem_usuario":
            conhecidos |= _no_texto(conteudo["texto"])
        elif tipo == "resultado_ferramenta" and conteudo.get("ok"):
            conhecidos |= _da_ferramenta(conteudo["saida"])
    for f in fundamentos:  # o texto da norma conferida também é fonte
        conhecidos |= _no_texto(f.texto)
    resposta, a = _conferir_numeros(dados["resposta"].strip(), conhecidos)
    exemplo_bruto = dados.get("exemplo")
    exemplo = exemplo_bruto.strip() if isinstance(exemplo_bruto, str) else ""
    # No exemplo o valor em reais é ilustrativo; percentual continua precisando de fonte.
    reais = {v for m in _FISCAL.finditer(exemplo) if m[1] for v in _leituras(m)}
    exemplo, b = _conferir_numeros(exemplo, conhecidos | reais)
    explicados = []
    c = False
    for fundamento in fundamentos:
        explicacao, tirou = _conferir_numeros(fundamento.explicacao, conhecidos)
        c = c or tirou
        explicados.append(
            Fundamento(fundamento.citacao, explicacao, fundamento.texto, fundamento.fonte_url)
        )
    for alerta in _textos(dados.get("alertas")):
        limpo, tirou = _conferir_numeros(alerta, conhecidos)
        c = c or tirou
        alertas.append(limpo)
    if a or b or c:
        alertas.append(
            "Um número foi retirado porque não veio da tabela fiscal, da norma nem da pergunta."
        )
    return Resposta(resposta, explicados, exemplo or None, alertas, not explicados)
