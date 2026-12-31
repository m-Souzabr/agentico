"""Balancete e relatório de faturamento FICTÍCIOS (empresa e números inventados)."""

import io
from decimal import Decimal

# código, nome (com recuo de 3 espaços por nível), anterior, débito, crédito, atual
CONTAS: list[tuple[int, str, str, str, str, str]] = [
    (1, "ATIVO", "1000.00", "500.00", "200.00", "1300.00"),
    (2, "   ESTOQUE", "1000.00", "500.00", "200.00", "1300.00"),
    (3, "      MERCADORIAS, PRODUTOS E INSUMOS", "1000.00", "500.00", "200.00", "1300.00"),
    (4, "RESULTADO", "0.00", "9000.00", "20000.00", "-11000.00"),
    (5, "   RECEITA BRUTA DE VENDAS E SERVIÇOS", "0.00", "0.00", "20000.00", "-20000.00"),
    (6, "      RECEITA DE PRESTAÇÃO DE SERVIÇOS", "0.00", "0.00", "20000.00", "-20000.00"),
    (7, "   DESPESAS VENDAS", "0.00", "1000.00", "0.00", "1000.00"),
    (8, "      DESPESAS COM PESSOAL", "0.00", "1000.00", "0.00", "1000.00"),
    (9, "   DESPESAS ADMINISTRATIVAS", "0.00", "8000.00", "0.00", "8000.00"),
    (10, "      DESPESAS COM PESSOAL", "0.00", "8000.00", "0.00", "8000.00"),
    (11, "PASSIVO", "-1000.00", "10700.00", "0.00", "9700.00"),
]


def linhas_balancete(
    contas: list[tuple[int, str, str, str, str, str]] | None = None,
) -> list[list[object]]:
    cabecalho: list[list[object]] = [
        ["Empresa:", "FARMÁCIA EXEMPLO LTDA", "", "", "", "", "", "", "Folha:", 1.0],
        ["C.N.P.J.:", "11.222.333/0001-81"],
        ["Período:", "01/10/2026 - 31/10/2026"],
        [],
        ["BALANCETE"],
        [],
        [
            "Código",
            "Descrição da conta",
            "",
            "",
            "Saldo Anterior",
            "",
            "Débito",
            "Crédito",
            "Saldo Atual",
        ],
    ]
    corpo: list[list[object]] = [
        [float(c), nome, "", "", float(a), "", float(d), float(cr), float(at)]
        for c, nome, a, d, cr, at in (contas or CONTAS)
    ]
    return [*cabecalho, *corpo, [], ["Sistema licenciado para ESCRITÓRIO EXEMPLO"]]


def xls(linhas: list[list[object]]) -> bytes:
    import xlwt

    livro = xlwt.Workbook()
    planilha = livro.add_sheet("Balancete")
    for i, linha in enumerate(linhas):
        for j, valor in enumerate(linha):
            if valor != "":
                planilha.write(i, j, valor)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def xlsx(linhas: list[list[object]]) -> bytes:
    from openpyxl import Workbook

    livro = Workbook()
    for linha in linhas:
        livro.active.append(linha)  # type: ignore[union-attr]
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


MESES_PT = ["Dezembro 2025", "Janeiro 2026", "Fevereiro 2026", "Março 2026", "Abril 2026",
            "Maio 2026", "Junho 2026", "Julho 2026", "Agosto 2026", "Setembro 2026",
            "Outubro 2026", "Novembro 2026"]  # fmt: skip


def _br(valor: Decimal) -> str:
    inteiro, centavos = f"{valor:.2f}".split(".")
    grupos: list[str] = []
    while len(inteiro) > 3:
        grupos.insert(0, inteiro[-3:])
        inteiro = inteiro[:-3]
    return ".".join([inteiro, *grupos]) + "," + centavos


def texto_faturamento(sem: tuple[str, ...] = (), total_errado: bool = False) -> str:
    linhas = [
        "RELATÓRIO DE FATURAMENTO Emissão: 30/12/2026",
        "Empresa: FARMÁCIA EXEMPLO LTDA",
        "CNPJ: 11.222.333/0001-81",
        "Período: 01/12/2025 a 30/11/2026",
        "MÊS ANO Saídas R$ Servicos R$ Outros R$ Total R$",
    ]
    total = Decimal(0)
    for i, mes in enumerate(MESES_PT):
        if mes in sem:
            continue
        saidas, servicos = Decimal(1000 + i), Decimal(9000 + i * 10)
        total += saidas + servicos
        nome, ano = mes.split()
        linhas.append(f"{nome} {ano} {_br(saidas)} {_br(servicos)} 0,00 {_br(saidas + servicos)}")
    declarado = total + (1 if total_errado else 0)
    linhas.append(f"Totais 0,00 0,00 0,00 {_br(declarado)}")
    return "\n".join(linhas)


def pdf(texto: str) -> bytes:
    """PDF mínimo, uma página, só com texto."""
    escapado = texto.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    conteudo = ["BT /F1 9 Tf 40 800 Td 11 TL"]
    for linha in escapado.splitlines():
        conteudo.append(f"({linha.encode('cp1252', 'replace').decode('latin-1')}) '")
    conteudo.append("ET")
    fluxo = "\n".join(conteudo).encode("latin-1")
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(fluxo) + fluxo + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    saida, posicoes = bytearray(b"%PDF-1.4\n"), []
    for n, corpo in enumerate(objetos, start=1):
        posicoes.append(len(saida))
        saida += b"%d 0 obj\n" % n + corpo + b"\nendobj\n"
    inicio = len(saida)
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    for p in posicoes:
        saida += b"%010d 00000 n \n" % p
    saida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objetos) + 1,
        inicio,
    )
    return bytes(saida)


def _serie(valores: list[tuple[str, Decimal]]) -> list[str]:
    pares = [f"{mes}   {_br(v)}" for mes, v in valores]
    return ["   ".join(pares[i : i + 4]) for i in range(0, len(pares), 4)]


def texto_pgdas(cnpj: str = "11.222.333/0001-81", rbt12: Decimal | None = None, folha_total: str | None = None,
                optante: str = "Sim", sem_mes: str = "") -> str:  # fmt: skip
    """Extrato fictício de 10/2026: receita de 20.000,00 e 12 meses anteriores de 10.000,00."""
    meses = [f"{m:02d}/2025" for m in range(10, 13)] + [f"{m:02d}/2026" for m in range(1, 10)]
    internas = [(m, Decimal(10000)) for m in meses if m != sem_mes]
    externas = [(m, Decimal(0)) for m in meses if m != sem_mes]
    folhas = [(m, Decimal(3000)) for m in [*meses, "10/2026"]]
    total12 = _br(rbt12 if rbt12 is not None else Decimal(120000))
    cabecalho = "IRPJ   CSLL   COFINS   PIS/Pasep   INSS/CPP   ICMS   IPI   ISS   Total"
    tributos = "10,00   20,00   30,00   40,00   50,00   60,00   0,00   70,00   280,00"
    return "\n".join([
        "Extrato do Simples Nacional", "Apuração Original", "PGDAS-D 2018 Versão 2.2.32",
        "1) Informações do Contribuinte",
        f"CNPJ Básico: {cnpj[:10]}   Nome Empresarial: FARMÁCIA EXEMPLO LTDA",
        f"Data de Abertura: 01/01/2000   Regime de Apuração: Competência   Optante pelo Simples Nacional: {optante}",
        "2) Informações da Apuração 11222333202610001", "Período de Apuração (PA): 10/2026",
        "Receita Bruta do PA (RPA) - Competência   20.000,00   0,00   20.000,00",
        f"Receita bruta acumulada nos doze meses anteriores ao PA   {total12}   0,00   {total12}", "(RBT12)",
        "Receita bruta acumulada nos doze meses anteriores ao PA", "proporcionalizada (RBT12p)",
        "Receita bruta acumulada no ano-calendário corrente (RBA)   110.000,00   0,00   110.000,00",
        "Receita bruta acumulada no ano-calendário anterior   130.000,00   0,00   130.000,00", "(RBAA)",
        "2.2) Receitas Brutas Anteriores (R$)", "2.2.1) Mercado Interno", *_serie(internas),
        "2.2.2) Mercado Externo", *_serie(externas),
        "2.3) Folha de Salários Anteriores (R$)", *_serie(folhas),
        f"2.3.1) Total de Folhas de Salários Anteriores (R$)  R$ {folha_total or '39.000,00'}",
        "2.4) Fator r", "Fator r = 0,30 - Anexo III",
        f"CNPJ Estabelecimento: {cnpj}", "Receita Bruta Informada: R$ 20.000,00",
        cabecalho, "1,00   0,00   0,00   0,00   0,00   0,00   0,00   0,00   1,00", "Valor Informado: 20.000,00",
        "4) Total Geral da Empresa", "Total do Débito Declarado (exigível + suspenso) (R$)", cabecalho, tributos,
        "5) DAS deste PA que foram reconhecidos como pagos",
    ])  # fmt: skip


def linhas_de_empresas() -> list[list[object]]:
    return [
        ["Relação de Empresas"],
        [],
        ["Código", "Razão Social", "CNPJ", "Regime Tributário", "Situação"],
        [1.0, "FARMÁCIA EXEMPLO LTDA", "11.222.333/0001-81", "Simples Nacional", "Ativa"],
        [2.0, "MERCADO EXEMPLO SA", 7526557000100.0, "Lucro Real", "Ativa"],
        [3.0, "LIVRARIA EXEMPLO", "55.666.777/0001-88", "Lucro Presumido", "Baixada"],
        [4.0, "PRODUTOR EXEMPLO", "123.456.789-09", "", "Ativa"],
        [5.0, "REPETIDA", "11.222.333/0001-81", "Simples Nacional", "Ativa"],
        [6.0, "ESQUISITA", "99.888.777/0001-66", "Imune", "Ativa"],
        ["Total de empresas: 6"],
    ]
