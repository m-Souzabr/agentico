"""O parecer aprovado como documento para o cliente final: um HTML só, pronto para tela, e-mail e PDF.

Só reorganiza o que o contador aprovou: nenhum valor é calculado, corrigido ou omitido aqui (a única conta
é a participação de cada parte no gráfico de composição). O desenho fica em `modelos/parecer.html`; como
escrever um gráfico no parecer está em `docs/especificacoes/modelo-do-parecer.md`.
"""

import base64
import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from banco import cnpj as cnpj_mod
from banco.artefatos import Parecer
from django.template.loader import render_to_string
from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe
from django.utils.timezone import localtime

from api.escritorio import em_data_uri

MESES = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
    "outubro", "novembro", "dezembro",
)  # fmt: skip
TIPOS = ("barras", "colunas", "linha", "composicao")
MAX_SERIES = 4
CORES_DAS_PARTES = (2, 3, 4, 1, 5, 6)  # o cinza, que indica "antes", não abre a composição
MAX_PARTES = len(CORES_DAS_PARTES)

_VALOR = re.compile(r"^([-−–]?)\s*(R\$)?\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d+))?\s*(%)?$")
_DINHEIRO = re.compile(r"[-−–]?R\$\s?\d[\d.]*(?:,\d{2})?")


def _chave(texto: str) -> str:
    sem = unicodedata.normalize("NFD", texto)
    return "".join(c for c in sem if not unicodedata.combining(c)).lower().strip()


def data_por_extenso(d: date) -> str:
    return f"{'1º' if d.day == 1 else d.day} de {MESES[d.month - 1]} de {d.year}"


def texto(t: str) -> SafeString:
    """Escapa tudo e aceita só **negrito**. Valor em reais não quebra de linha."""
    seguro = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", str(escape(t)))
    return mark_safe(_DINHEIRO.sub(lambda m: f'<span class="valor">{m[0]}</span>', seguro))  # noqa: S308


# Gráficos ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Numero:
    texto: str
    valor: float
    unidade: str  # "R$", "%" ou ""


def ler_numero(t: str) -> Numero | None:
    """Número só quando o texto é exatamente um número: "R$ 1.200,50", "−3,2%", "48"."""
    m = _VALOR.match(t.strip())
    if not m or (m[2] and m[5]):
        return None
    v = float(m[3].replace(".", "") + "." + (m[4] or "0"))
    return Numero(t.strip(), -v if m[1] else v, m[2] or m[5] or "")


@dataclass
class Grafico:
    """Sempre leva a tabela: é ela que aparece sem gráficos, ou se algum valor não puder ser desenhado."""

    titulo: str
    tipo: str = ""  # vazio: só a tabela
    nota: str = ""
    series: list[str] = field(default_factory=list)
    linhas: list[tuple[str, list[str]]] = field(default_factory=list)
    desenho: dict[str, Any] = field(default_factory=dict)

    @property
    def tabela(self) -> bool:
        return self.tipo not in ("barras", "composicao")  # nesses, todo valor já está escrito


def _marca(unidade: str, v: float) -> str:
    sinal, n, sufixo = "−" if v < 0 else "", abs(v), ""
    for corte, nome in ((1e6, " mi"), (1e3, " mil")):
        if n >= corte:
            n, sufixo = n / corte, nome
            break
    t = f"{n:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{sinal}{'R$ ' if unidade == 'R$' else ''}{t}{sufixo}{'%' if unidade == '%' else ''}"


def _eixo(valores: list[float]) -> tuple[float, float, list[float]]:
    """Começa sempre no zero, com poucas marcas em números redondos."""
    menor, maior = min(0.0, *valores), max(0.0, *valores)
    bruto = (maior - menor or 1.0) / 5
    base = 10 ** math.floor(math.log10(bruto))
    passo = next(m * base for m in (1, 2, 2.5, 5, 10) if m * base >= bruto * 0.999)
    de, ate = math.floor(menor / passo), max(math.ceil(maior / passo), 1 if menor == 0 else 0)
    return de * passo, ate * passo, [i * passo for i in range(de, ate + 1)]


def _p(v: float) -> str:
    return f"{v:.2f}"  # ponto decimal, para o CSS


def _desenhar(g: Grafico, tipo: str, destaque: str) -> None:
    """Preenche tipo e desenho. Se os dados não servem para o tipo pedido, fica só a tabela."""
    lidos = [[ler_numero(t) for t in valores] for _, valores in g.linhas]
    numeros = [n for linha in lidos for n in linha if n is not None]
    n_series = len(lidos[0]) if lidos else 0
    if (
        tipo not in TIPOS
        or len(lidos) < 2
        or any(len(linha) != n_series or None in linha for linha in lidos)
        or len({n.unidade for n in numeros}) != 1
        or n_series > MAX_SERIES
        or (n_series > 1 and (tipo in ("barras", "composicao") or len(g.series) != n_series))
    ):
        return
    unidade, valores = numeros[0].unidade, [n.valor for n in numeros]
    de, ate, marcas = _eixo(valores)
    faixa = ate - de
    if tipo == "barras":
        # Sem folga no fim: o valor fica ao lado do trilho, não dentro dele.
        menor, maior = min(0.0, *valores), max(0.0, *valores)
        total = maior - menor or 1.0
        g.desenho = {
            "zero": _p(-menor / total * 100),
            "barras": [
                {
                    "rotulo": rotulo, "texto": n.texto, "negativo": n.valor < 0,
                    "apagada": bool(destaque) and _chave(rotulo) != _chave(destaque),
                    "inicio": _p((min(n.valor, 0) - menor) / total * 100),
                    "largura": _p(abs(n.valor) / total * 100),
                }
                for (rotulo, _), n in zip(g.linhas, numeros, strict=True)
            ],
        }  # fmt: skip
    elif tipo == "composicao":
        soma = sum(valores)
        if min(valores) < 0 or soma <= 0 or len(valores) > MAX_PARTES:
            return
        g.desenho = {
            "partes": [
                {"rotulo": r, "texto": n.texto, "largura": _p(n.valor / soma * 100),
                 "parte": f"{n.valor / soma * 100:.0f}%", "cabe": n.valor / soma >= 0.1, "cor": cor}
                for (r, _), n, cor in zip(g.linhas, numeros, CORES_DAS_PARTES, strict=False)
            ]
        }  # fmt: skip
    else:
        g.desenho = {
            "marcas": [{"texto": _marca(unidade, m), "base": _p((m - de) / faixa * 100)} for m in marcas],
            "zero": _p(-de / faixa * 100),
            "grupos": [
                {
                    "rotulo": rotulo,
                    "colunas": [
                        {"texto": n.texto, "serie": g.series[i] if g.series else rotulo,
                         "negativo": n.valor < 0, "altura": _p(abs(n.valor) / faixa * 100),
                         "base": _p((min(n.valor, 0) - de) / faixa * 100)}
                        for i, n in enumerate(linha) if n
                    ],
                }
                for (rotulo, _), linha in zip(g.linhas, lidos, strict=True)
            ],
        }  # fmt: skip
        if tipo == "linha":
            passo = 100 / len(lidos)
            tracos = []
            for i in range(n_series):
                pontos = [
                    (_p((k + 0.5) * passo), _p((linha[i].valor - de) / faixa * 100))  # type: ignore[union-attr]
                    for k, linha in enumerate(lidos)
                ]
                caminho = " ".join(f"{x},{_p(100 - float(y))}" for x, y in pontos)
                tracos.append({"caminho": caminho, "pontos": pontos})
            g.desenho["tracos"] = tracos
    g.tipo = tipo


def ler_grafico(titulo: str, linhas: list[str], desenhar: bool) -> Grafico:
    g = Grafico(titulo)
    tipo = destaque = ""
    for rotulo, valor in _itens(linhas):
        opcao = _chave(rotulo)
        if opcao == "tipo":
            tipo = _chave(valor)
        elif opcao == "series":
            g.series = [s.strip() for s in valor.split(";")]
        elif opcao == "destaque":
            destaque = valor
        elif opcao == "nota":
            g.nota = valor
        else:
            g.linhas.append((rotulo, [v.strip() for v in valor.split(";")]))
    if desenhar:
        _desenhar(g, tipo, destaque)
    return g


# Texto do parecer -------------------------------------------------------------------------------------


@dataclass
class Secao:
    titulo: str
    linhas: list[str] = field(default_factory=list)
    graficos: list[Grafico] = field(default_factory=list)

    @property
    def itens(self) -> list[tuple[str, str]]:
        return _itens(self.linhas)

    @property
    def blocos(self) -> list[dict[str, Any]]:
        return _blocos(self.linhas)

    @property
    def paragrafos(self) -> list[dict[str, Any]]:
        """O que não é item de lista, para as seções que o modelo mostra de outro jeito."""
        return [b for b in self.blocos if b["tipo"] != "lista"]


_ITEM = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+(.*)$")


def _itens(linhas: list[str]) -> list[tuple[str, str]]:
    saida = []
    for linha in linhas:
        if m := _ITEM.match(linha):
            rotulo, dois_pontos, valor = m[1].strip().partition(": ")
            saida.append((rotulo, valor.strip()) if dois_pontos else (m[1].strip(), ""))
    return saida


def _blocos(linhas: list[str]) -> list[dict[str, Any]]:
    """Parágrafo, lista, tabela e subtítulo: o que um parecer usa do Markdown."""
    saida: list[dict[str, Any]] = []
    aberto = False  # a linha anterior continua o bloco?
    for bruta in linhas:
        linha = bruta.strip()
        if not linha:
            aberto = False
            continue
        if linha.startswith("###"):
            saida.append({"tipo": "subtitulo", "texto": linha.lstrip("# ").strip()})
            aberto = False
            continue
        if m := _ITEM.match(bruta):
            if not (saida and saida[-1]["tipo"] == "lista"):
                saida.append({"tipo": "lista", "itens": []})
            saida[-1]["itens"].append(m[1].strip())
        elif linha.startswith("|") and linha.endswith("|"):
            celulas = [c.strip() for c in linha[1:-1].split("|")]
            if not (aberto and saida and saida[-1]["tipo"] == "tabela"):
                saida.append({"tipo": "tabela", "cabecalho": celulas, "linhas": []})
            elif not all(re.fullmatch(r":?-+:?", c) for c in celulas):
                saida[-1]["linhas"].append(celulas)
        elif aberto and saida[-1]["tipo"] == "lista":
            saida[-1]["itens"][-1] += f" {linha}"
        elif aberto and saida[-1]["tipo"] == "paragrafo":
            saida[-1]["texto"] += f" {linha}"
        else:
            saida.append({"tipo": "paragrafo", "texto": linha})
        aberto = True
    return saida


def ler_secoes(md: str, graficos: bool = True) -> list[Secao]:
    """As seções `##`, com cada `## Gráfico: título` preso à seção que veio antes."""
    linhas = md.splitlines()
    if linhas and linhas[0].strip() == "---":  # cabeçalho do arquivo .md
        fim = next((i for i, x in enumerate(linhas[1:], 1) if x.strip() == "---"), 0)
        linhas = linhas[fim + 1 :] if fim else linhas
    brutas = [Secao("")]
    for linha in linhas:
        if m := re.match(r"^##\s+(.+?)\s*#*\s*$", linha):
            brutas.append(Secao(m[1]))
        elif not re.match(r"^#\s", linha):  # o título do parecer vem do cadastro
            brutas[-1].linhas.append(linha)
    secoes: list[Secao] = []
    for s in brutas:
        if _chave(s.titulo).startswith("grafico:"):
            if not secoes:
                secoes.append(Secao("Resultado"))
            secoes[-1].graficos.append(ler_grafico(s.titulo.split(":", 1)[1].strip(), s.linhas, graficos))
        elif s.titulo or any(x.strip() for x in s.linhas):
            secoes.append(s)
    return secoes


def _e_diferenca(rotulo: str) -> bool:
    return _chave(rotulo).startswith(("diferenca", "efeito"))


def _comparacao(resultado: Secao) -> Grafico | None:
    """As barras dos valores em reais do resultado, se o parecer não trouxer as suas."""
    itens = [(r, v) for r, v in resultado.itens if (n := ler_numero(v)) and n.unidade == "R$"]
    comparar = [(r, [v]) for r, v in itens if not _e_diferenca(r)]
    if any(g.tipo == "barras" for g in resultado.graficos) or not 2 <= len(comparar) <= 6:
        return None
    g = Grafico("Comparação dos valores", linhas=comparar)
    _desenhar(g, "barras", comparar[-1][0])
    return g if g.tipo else None


@cache
def _fonte() -> str:
    arquivo = Path(__file__).parent / "modelos" / "hanken-grotesk.woff2"
    return base64.b64encode(arquivo.read_bytes()).decode()


def _aviso(p: Parecer, hoje: date) -> str:
    a = p.artefato
    if a.estado == "substituido":
        return "Não entregar: há uma versão mais nova deste parecer."
    if a.estado == "revisar":
        return "Não entregar: uma regra ou premissa usada aqui mudou, e o parecer precisa de revisão."
    if a.validade and a.validade < hoje:
        return f"Não entregar: este parecer venceu em {data_por_extenso(a.validade)}."
    return ""


def _rodape(p: Parecer) -> str:
    """Vai dentro de uma string do CSS: só passam caracteres que não a fecham."""
    return re.sub(r"[^\w .,-]", "", f"{p.escritorio_nome} - {p.cliente_nome}".replace("&", "e"))


PROPRIAS = (
    "conclusao", "resultado", "projecoes", "recomendacoes", "providencias", "premissas", "quando rever",
)  # fmt: skip


def parecer_html(p: Parecer, hoje: date, *, graficos: bool = True, nonce: str = "") -> str:
    """Com `nonce`, sai com a barra de ações do app; sem, é o arquivo limpo que vai para o cliente."""
    a = p.artefato
    por_nome: dict[str, Secao] = {}
    outras: list[Secao] = []
    for s in ler_secoes(a.conteudo_md, graficos):
        chave = _chave(s.titulo)
        if chave in PROPRIAS and chave not in por_nome:
            por_nome[chave] = s
        else:
            outras.append(s)
    resultado = por_nome.get("resultado")
    comparacao = _comparacao(resultado) if resultado and graficos else None
    nas_barras = {rotulo for rotulo, _ in comparacao.linhas} if comparacao else set()
    contexto = {
        "titulo": a.titulo,
        "escritorio": p.escritorio_nome,
        "logo": em_data_uri(p.logo),
        "crc": p.aprovador_crc,
        "cliente": p.cliente_nome,
        "cnpj": cnpj_mod.formatar(p.cliente_cnpj) if p.cliente_cnpj else "",
        "rodape": _rodape(p),
        "periodo": f"{MESES[a.competencia.month - 1]} de {a.competencia.year}" if a.competencia else "",
        "aprovador": p.aprovador_nome,
        "aprovado_em": data_por_extenso(localtime(a.aprovado_em).date()) if a.aprovado_em else "",
        "validade": data_por_extenso(a.validade) if a.validade else "",
        "versao": a.versao,
        "fontes": a.fontes,
        "aviso": _aviso(p, hoje),
        "secoes": {k.replace(" ", "_"): v for k, v in por_nome.items()},
        "outras": outras,
        "comparacao": [comparacao] if comparacao else [],
        # O que já está escrito nas barras não se repete embaixo delas.
        "pares": [i for i in resultado.itens if i[0] not in nas_barras] if resultado else [],
        "com_graficos": graficos,
        "nonce": nonce,
        "fonte": _fonte(),
    }
    return render_to_string("parecer.html", contexto)
