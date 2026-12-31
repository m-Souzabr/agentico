"""Importar clientes do Domínio pela API. Empresas e números FICTÍCIOS."""

import io
from typing import Any

import httpx
from openpyxl import Workbook

from tests.conftest import Ambiente

A, B = "11.222.333/0001-81", "55.666.777/0001-81"
CONTAS: list[tuple[int, str, float, float, float, float]] = [
    (1, "ATIVO", 1000, 500, 200, 1300),
    (2, "   MERCADORIAS, PRODUTOS E INSUMOS", 1000, 500, 200, 1300),
    (4, "RESULTADO", 0, 9000, 20300, -11300),
    (5, "   RECEITA BRUTA DE VENDAS E SERVIÇOS", 0, 0, 20000, -20000),
    (6, "   OUTRAS RECEITAS OPERACIONAIS", 0, 0, 300, -300),
    (7, "      BONIFICAÇÕES RECEBIDAS", 0, 0, 300, -300),
    (8, "   DESPESAS COM PESSOAL", 0, 9000, 0, 9000),
    (9, "PASSIVO", -1000, 11000, 0, 10000),
]


def _xlsx(linhas: list[list[Any]]) -> bytes:
    livro = Workbook()
    for linha in linhas:
        livro.active.append(linha)  # type: ignore[union-attr]
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def balancete(cnpj: str | None = A, periodo: str = "01/10/2026 - 31/10/2026", contas: Any = CONTAS) -> bytes:
    cabecalho: list[list[Any]] = [["Empresa:", "FARMÁCIA EXEMPLO LTDA"], ["Período:", periodo]]
    if cnpj:
        cabecalho.append(["C.N.P.J.:", cnpj])
    titulos = ["Código", "Descrição da conta", "Saldo Anterior", "Débito", "Crédito", "Saldo Atual"]
    return _xlsx([*cabecalho, titulos, *[list(c) for c in contas]])


def relacao() -> bytes:
    return _xlsx([
        ["Código", "Razão Social", "CNPJ", "Regime", "Situação"],
        [1, "FARMÁCIA EXEMPLO LTDA", A, "Simples Nacional", "Ativa"],
        [2, "LIVRARIA EXEMPLO", B, "Lucro Presumido", "Baixada"],
    ])  # fmt: skip


class Tela:
    def __init__(self, amb: Ambiente, email: str = "ana@x.com") -> None:
        self.amb = amb
        amb.usuario(amb.escritorio(email), email)
        self.h = amb.entrar(email)
        self.id = self.post("").json()["aberta"]["id"]

    def post(self, caminho: str, json: Any = None, files: Any = None) -> httpx.Response:
        return self.amb.http.post(f"/importacoes{caminho}", headers=self.h, json=json, files=files)

    def acao(self, caminho: str, json: Any = None) -> httpx.Response:
        return self.post(f"/{self.id}/{caminho}", json=json or {})

    def enviar(self, *arquivos: tuple[str, bytes]) -> dict[str, Any]:
        r = self.post(f"/{self.id}/arquivos", files=[("arquivos", a) for a in arquivos])
        assert r.status_code == 200, r.text
        return dict(r.json())

    def clientes(self) -> list[dict[str, Any]]:
        return list(self.amb.http.get("/clientes", headers=self.h).json())


def test_fluxo_inteiro_da_relacao_a_carteira_e_desfazer(amb: Ambiente) -> None:
    t = Tela(amb)
    r = t.post(f"/{t.id}/empresas", files={"arquivo": ("relacao.xlsx", relacao())})
    assert r.status_code == 200, r.text
    escolhidas = {e["nome"]: e["escolhida"] for e in r.json()["importacao"]["empresas"]}
    assert escolhidas == {"FARMÁCIA EXEMPLO LTDA": True, "LIVRARIA EXEMPLO": False}

    corpo = t.enviar(("out.xlsx", balancete()), ("lixo.xlsx", b"nada"), ("outro.pdf", b"%PDF-1.4 x"))
    motivos = {x["arquivo"]: x["motivo"] for x in corpo["recusados"]}
    assert "Excel" in motivos["lixo.xlsx"] and "PDF" in motivos["outro.pdf"]
    empresa = corpo["importacao"]["empresas"][0]
    (mes,) = empresa["meses"]
    assert (mes["receita"], mes["compras"], mes["folha"]) == ("20000.00", "500.00", "9000.00")
    assert mes["fecha"] is True and mes["aproximados"] == ["compras", "folha"]
    assert "out.xlsx: linha" in mes["origens"]["receita"]
    assert mes["duvidas"] == [
        {"codigo": "7", "nome": "BONIFICAÇÕES RECEBIDAS", "valor": "300.00", "resposta": None}
    ]

    barrado = t.acao("adicionar")
    assert barrado.status_code == 422 and "Responda sobre 1 conta" in barrado.json()["detail"]
    resposta = {
        "empresa_id": empresa["id"],
        "codigo": "7",
        "nome": "BONIFICAÇÕES RECEBIDAS",
        "resposta": "venda",
    }
    r = t.acao("respostas", resposta)
    assert r.json()["importacao"]["empresas"][0]["meses"][0]["receita"] == "20300.00"
    assert r.json()["importacao"]["pendencias"] == []

    r = t.acao("adicionar")
    assert r.status_code == 200 and r.json()["importacao"]["estado"] == "adicionada"
    (cliente,) = t.clientes()
    assert (cliente["cnpj"], cliente["regime"], cliente["sem_estimativa"]) == (
        "11222333000181",
        "simples",
        False,
    )
    grupos = amb.http.get(f"/clientes/{cliente['id']}/documentos", headers=t.h).json()
    assert grupos[0]["competencia"] == "2026-10-01" and grupos[0]["documentos"][0]["nome"] == "out.xlsx"

    situacao = amb.http.get("/importacoes", headers=t.h).json()
    assert situacao["aberta"] is None and situacao["ultima"]["id"] == t.id
    r = t.acao("desfazer")
    assert r.status_code == 200 and r.json()["importacao"]["estado"] == "aberta"
    assert t.clientes() == []
    assert amb.http.get(f"/clientes/{cliente['id']}", headers=t.h).status_code == 404


def test_so_com_o_cadastro_entra_sem_estimativa(amb: Ambiente) -> None:
    t = Tela(amb)
    t.post(f"/{t.id}/empresas", files={"arquivo": ("relacao.xlsx", relacao())})
    assert t.acao("adicionar").status_code == 200
    assert t.clientes()[0]["sem_estimativa"] is True


def test_balancete_sem_cnpj_e_ligado_pela_pessoa(amb: Ambiente) -> None:
    t = Tela(amb)
    t.post(f"/{t.id}/empresas", files={"arquivo": ("relacao.xlsx", relacao())})
    (arquivo,) = t.enviar(("b.xlsx", balancete(cnpj=None)))["importacao"]["arquivos"]
    assert arquivo["empresa_id"] is None and arquivo["empresa_no_arquivo"] == "FARMÁCIA EXEMPLO LTDA"
    r = t.acao(f"arquivos/{arquivo['id']}/ligar", {"cnpj": A})
    assert r.json()["importacao"]["arquivos"][0]["empresa_id"] is not None
    r = t.acao(f"arquivos/{arquivo['id']}/remover")
    assert r.json()["importacao"]["arquivos"] == []


def test_balancete_de_varios_meses_e_recusado(amb: Ambiente) -> None:
    corpo = Tela(amb).enviar(("b.xlsx", balancete(periodo="01/01/2026 - 31/10/2026")))
    assert "mais de um mês" in corpo["recusados"][0]["motivo"]


def test_receita_zerada_no_encerramento_avisa(amb: Ambiente) -> None:
    contas = [(5, "RECEITA BRUTA DE VENDAS E SERVIÇOS", -180000, 200000, 20000, 0),
              (9, "PASSIVO", 180000, 20000, 200000, 0)]  # fmt: skip
    corpo = Tela(amb).enviar(("dez.xlsx", balancete(periodo="01/12/2026 - 31/12/2026", contas=contas)))
    (mes,) = corpo["importacao"]["empresas"][0]["meses"]
    assert mes["receita"] is None
    assert any("zerada pelo encerramento" in a for a in mes["avisos"])


def test_mudar_regime_e_escolha(amb: Ambiente) -> None:
    t = Tela(amb)
    e = t.enviar(("b.xlsx", balancete()))["importacao"]["empresas"][0]
    assert e["regime"] is None and e["escolhida"]
    r = t.acao(f"empresas/{e['id']}", {"regime": "real", "escolhida": False})
    mudada = r.json()["importacao"]["empresas"][0]
    assert (mudada["regime"], mudada["escolhida"]) == ("real", False)
    assert t.acao(f"empresas/{e['id']}", {"regime": "mei"}).status_code == 422


def test_exige_login_csrf_e_isola_escritorios(amb: Ambiente) -> None:
    t = Tela(amb)
    assert amb.http.get("/importacoes", headers={"Cookie": ""}).status_code == 401
    sem_csrf = {"Cookie": t.h["Cookie"], "X-CSRFToken": "x"}
    assert amb.http.post("/importacoes", headers=sem_csrf).status_code == 403
    outro = Tela(amb, "bia@y.com")
    assert outro.id != t.id
    outro.id = t.id
    assert outro.acao("adicionar").status_code == 404
    r = outro.post(f"/{t.id}/arquivos", files=[("arquivos", ("b.xlsx", balancete()))])
    assert r.status_code == 404


def test_descartar_libera_para_comecar_outra(amb: Ambiente) -> None:
    t = Tela(amb)
    assert t.acao("descartar").json()["importacao"]["estado"] == "descartada"
    assert t.post("").json()["aberta"]["id"] != t.id


def _pdf(textos: list[tuple[float, float, str]]) -> bytes:
    """PDF mínimo com cada texto (x, y, texto) no seu lugar."""
    fluxo = "\n".join(f"BT /F1 6 Tf 1 0 0 1 {x} {y} Tm ({t}) Tj ET" for x, y, t in textos).encode("cp1252")
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(fluxo) + fluxo + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]  # fmt: skip
    saida, posicoes = b"%PDF-1.4\n", []
    for n, corpo in enumerate(objetos, start=1):
        posicoes.append(len(saida))
        saida += b"%d 0 obj\n" % n + corpo + b"\nendobj\n"
    tabela = b"".join(b"%010d 00000 n \n" % p for p in posicoes)
    return saida + (
        b"xref\n0 6\n0000000000 65535 f \n" + tabela
        + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % len(saida)
    )  # fmt: skip


def _br(v: float) -> str:
    return f"{abs(v):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def test_balancete_e_faturamento_em_pdf(amb: Ambiente) -> None:
    topo = [(0, 830, "Empresa:"), (44, 830, "FARMÁCIA EXEMPLO LTDA"), (0, 820, "C.N.P.J.:"), (44, 820, A),
            (0, 810, "Período:"), (44, 810, "01/10/2026 - 31/10/2026"), (260, 800, "BALANCETE")]  # fmt: skip
    tabela = [
        (x, 760 - 10 * i, t)
        for i, (codigo, nome, ant, deb, cre, atu) in enumerate(CONTAS)
        for x, t in (
            (20, str(codigo)), (40 + 2 * (len(nome) - len(nome.lstrip())), nome.strip()),
            (300, _br(ant) + ("C" if ant < 0 else "D")), (380, _br(deb)), (450, _br(cre)),
            (520, _br(atu) + ("C" if atu < 0 else "D")),
        )
    ]  # fmt: skip
    linhas = [
        "RELATÓRIO DE FATURAMENTO", "Empresa: FARMÁCIA EXEM", f"CNPJ: {A}",
        "Período: 01/09/2026 a 31/10/2026",
        "Setembro 2026 1.000,00 8.000,00 0,00 9.000,00", "Outubro 2026 2.000,00 18.000,00 0,00 20.000,00",
        "Totais 3.000,00 26.000,00 0,00 29.000,00",
    ]  # fmt: skip
    t = Tela(amb)
    corpo = t.enviar(
        ("fat.pdf", _pdf([(40, 800 - 12 * i, x) for i, x in enumerate(linhas)])),
        ("out.pdf", _pdf([*topo, *tabela])),
        ("contrato.pdf", _pdf([(40, 800, "CONTRATO SOCIAL")])),
    )
    assert [r["arquivo"] for r in corpo["recusados"]] == ["contrato.pdf"]
    assert "Não reconheci este PDF" in corpo["recusados"][0]["motivo"]
    imp = corpo["importacao"]
    assert {a["tipo"] for a in imp["arquivos"]} == {"faturamento", "balancete"}
    (empresa,) = imp["empresas"]
    assert empresa["nome"] == "FARMÁCIA EXEMPLO LTDA" and empresa["tem_balancete"] is True
    setembro, outubro = empresa["meses"]
    assert (setembro["receita"], setembro["compras"], setembro["fecha"]) == ("9000.00", None, None)
    assert (outubro["receita"], outubro["compras"], outubro["folha"]) == ("20000.00", "500.00", "9000.00")
    assert outubro["fecha"] is True and outubro["avisos"] == []
