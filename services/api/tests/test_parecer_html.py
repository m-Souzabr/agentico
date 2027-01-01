"""O documento do cliente final. Empresas e valores FICTÍCIOS."""

from datetime import date
from uuid import UUID

import pytest

from api.parecer_html import ler_grafico, ler_numero, ler_secoes, texto
from tests.conftest import Ambiente, parecer

MD = """# Título que o modelo ignora

## Conclusão

A empresa paga R$ 50,00 a mais. <script>alert(1)</script>

## Resultado

- Hoje: R$ 100,00
- Com a reforma: R$ 150,00
- Diferença: −R$ 50,00

## Gráfico: Vendas por mês

- Tipo: linha
- Séries: Empresas; Consumidores
- Jan: R$ 10,00; R$ 20,00
- Fev: R$ 15,00; R$ 25,00

## Seção nova

Texto que o modelo não conhece.
"""


def _abrir(
    amb: Ambiente, md: str = MD, estado: str = "aprovado", validade: str | None = None
) -> tuple[str, dict[str, str]]:
    esc = amb.escritorio("Escritório A")
    amb.usuario(esc, "ana@x.com")
    h = amb.entrar("ana@x.com")
    corpo = {"nome": "Serra & Fina", "cnpj": "11.222.333/0001-81"}
    cid = amb.http.post("/clientes", headers=h, json=corpo).json()["id"]
    pid = parecer(amb, esc, UUID(cid), "Impacto da reforma", md, estado=estado, validade=validade)
    return f"/pareceres/{pid}/cliente", h


def test_documento_traz_o_parecer_inteiro_e_escapa_o_texto(amb: Ambiente) -> None:
    url, h = _abrir(amb)
    assert amb.http.get(url).status_code == 401
    r = amb.http.get(url, headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "default-src 'none'" in r.headers["content-security-policy"]
    for trecho in (
        "Escritório A", "Serra &amp; Fina", "11.222.333/0001-81", "Marcia", "CRC ____", "Imprimir",
        "Com a reforma", "−R$ 50,00", "Vendas por mês", "<polyline", 'class="barras"', "Seção nova",
        "Texto que o modelo não conhece.", "balancete.pdf", "&lt;script&gt;alert(1)",
    ):  # fmt: skip
        assert trecho in r.text, trecho
    assert "Título que o modelo ignora" not in r.text and "Não entregar" not in r.text


def test_baixar_e_tirar_os_graficos(amb: Ambiente) -> None:
    url, h = _abrir(amb)
    r = amb.http.get(f"{url}?baixar=sim&graficos=nao", headers=h)
    assert 'filename="parecer-serra-fina-impacto-da-reforma.html"' in r.headers["content-disposition"]
    assert "<script" not in r.text and "<polyline" not in r.text and 'class="barras"' not in r.text
    for valor in ("R$ 100,00", "R$ 150,00", "R$ 10,00", "R$ 25,00"):
        assert valor in r.text


@pytest.mark.parametrize(
    "estado, validade", [("revisar", None), ("substituido", None), ("aprovado", "2027-06-30")]
)
def test_avisa_para_nao_entregar(amb: Ambiente, estado: str, validade: str | None) -> None:
    amb.config.hoje = lambda: date(2027, 7, 1)
    url, h = _abrir(amb, estado=estado, validade=validade)
    assert "Não entregar" in amb.http.get(f"{url}?baixar=sim", headers=h).text


def test_outro_escritorio_nao_abre(amb: Ambiente) -> None:
    url, _ = _abrir(amb)
    outro = amb.escritorio("B")
    amb.usuario(outro, "b@x.com")
    assert amb.http.get(url, headers=amb.entrar("b@x.com")).status_code == 404


def test_numero_so_quando_o_texto_e_um_numero() -> None:
    lidos = {t: ler_numero(t) for t in ("R$ 1.200,50", "−R$ 3", "-2,5%", "48", "R$ 5%", "muito", "1.5", "")}
    assert {t: n.valor if n else None for t, n in lidos.items()} == {
        "R$ 1.200,50": 1200.5, "−R$ 3": -3, "-2,5%": -2.5, "48": 48,
        "R$ 5%": None, "muito": None, "1.5": None, "": None,
    }  # fmt: skip


def test_geometria_das_barras_e_do_eixo() -> None:
    barras = ler_grafico("G", ["- Tipo: barras", "- A: R$ 75", "- B: −R$ 25"], True).desenho
    assert barras["zero"] == "25.00"
    assert [(b["inicio"], b["largura"]) for b in barras["barras"]] == [("25.00", "75.00"), ("0.00", "25.00")]
    colunas = ler_grafico("G", ["- Tipo: colunas", "- A: R$ 212.000", "- B: R$ 50.000"], True).desenho
    assert [m["texto"] for m in colunas["marcas"]][::5] == ["R$ 0", "R$ 250 mil"]
    assert colunas["grupos"][1]["colunas"][0]["altura"] == "20.00"


@pytest.mark.parametrize(
    "linhas",
    [
        ["- Tipo: barras", "- A: R$ 1", "- B: muito"],
        ["- Tipo: barras", "- A: R$ 1", "- B: 2%"],
        ["- Tipo: pizza", "- A: 1", "- B: 2"],
        ["- Tipo: composicao", "- A: 1", "- B: -2"],
        ["- Tipo: linha", "- A: 1; 2", "- B: 3; 4"],  # duas séries sem nome
        ["- Tipo: colunas", "- Séries: X; Y", "- A: 1; 2", "- B: 3"],
    ],
)
def test_o_que_nao_da_para_desenhar_vira_tabela(linhas: list[str]) -> None:
    g = ler_grafico("G", linhas, True)
    assert g.tipo == "" and g.tabela and [r for r, _ in g.linhas] == ["A", "B"]


def test_secoes_e_texto() -> None:
    md = "---\ntitulo: x\n---\n## Um\n\n1. a\n2. b\n   segue\n\n| C | D |\n|---|---|\n| 1 | 2 |\n"
    secoes = ler_secoes(md)
    assert secoes[0].blocos == [
        {"tipo": "lista", "itens": ["a", "b segue"]},
        {"tipo": "tabela", "cabecalho": ["C", "D"], "linhas": [["1", "2"]]},
    ]
    assert texto("**a** <i> R$ 1,00") == '<strong>a</strong> &lt;i&gt; <span class="valor">R$ 1,00</span>'


def test_logo_e_crc_do_cadastro_saem_no_parecer(amb: Ambiente) -> None:
    url, h = _abrir(amb)
    with amb.banco() as con:  # quem aprovou ganha uma senha conhecida: a mesma dos testes
        (email,) = con.execute("SELECT email FROM usuario WHERE nome = 'Marcia'").fetchone() or ("",)
    marcia = amb.entrar(email)
    png = b"\x89PNG\r\n\x1a\n0"
    assert amb.http.post("/escritorio/crc", headers=marcia, json={"crc": "errado"}).status_code == 422
    assert amb.http.post("/escritorio/crc", headers=h, json={"crc": "SP-123456/O-7"}).status_code == 403
    assert amb.http.post("/escritorio/crc", json={"crc": "SP-123456/O-7"}).status_code == 401
    assert "Falta o CRC" in amb.http.get(url, headers=h).text
    r = amb.http.post("/escritorio/crc", headers=marcia, json={"crc": "sp-123456/o-7"})
    assert (r.json()["crc"], r.json()["pode_mudar_crc"]) == ("SP-123456/O-7", True)
    ruim = {"arquivo": ("logo.png", b"<svg/>")}
    assert amb.http.post("/escritorio/logo", headers=marcia, files=ruim).status_code == 422
    assert amb.http.post("/escritorio/logo", headers=h, files={"arquivo": ("l.png", png)}).status_code == 403
    r = amb.http.post("/escritorio/logo", headers=marcia, files={"arquivo": ("l.png", png)})
    assert r.json()["logo"].startswith("data:image/png;base64,")
    html = amb.http.get(url, headers=h).text
    assert "CRC SP-123456/O-7" in html and "Falta o CRC" not in html
    assert 'src="data:image/png;base64,' in html and 'alt="Escritório A"' in html
    assert amb.http.delete("/escritorio/logo", headers=marcia).json()["logo"] is None
