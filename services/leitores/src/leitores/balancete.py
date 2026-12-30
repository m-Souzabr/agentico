"""Leitor de balancete (Excel .xls ou .xlsx, como o Domínio gera).

Lê as contas como estão, confere que cada linha fecha (saldo anterior + débito - crédito = saldo
atual) e identifica receita, compras e folha do mês. Não calcula imposto nenhum e não usa IA.

Convenção de sinal do arquivo: saldo devedor positivo, credor negativo. Débito e crédito do mês
vêm sempre positivos.
"""

import io
import re
import struct
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from leitores.erros import ArquivoInvalido

TAMANHO_MAXIMO = 10 * 1024 * 1024
_CENTAVO = Decimal("0.01")
_CNPJ = re.compile(r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}")
_PERIODO = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s*-\s*(\d{2})/(\d{2})/(\d{4})")
_ESPACOS_POR_NIVEL = 3  # o Domínio recua 3 espaços por nível da conta


@dataclass(frozen=True)
class Conta:
    codigo: str
    nome: str
    nivel: int
    saldo_anterior: Decimal
    debito: Decimal
    credito: Decimal
    saldo_atual: Decimal
    linha: int  # linha na planilha, a partir de 1


@dataclass(frozen=True)
class Valor:
    """Um número do diagnóstico com a origem dele."""

    valor: Decimal
    origem: str
    aproximado: bool = False
    nota: str = ""


@dataclass(frozen=True)
class Balancete:
    empresa: str
    cnpj: str
    inicio: date
    fim: date
    contas: list[Conta]
    receita: Valor | None
    compras: Valor | None
    folha: Valor | None
    avisos: list[str] = field(default_factory=list)  # o que não foi achado ou não fecha


def _sem_acento(texto: str) -> str:
    base = unicodedata.normalize("NFD", texto)
    return "".join(c for c in base if not unicodedata.combining(c)).upper().strip()


def _decimal(valor: object) -> Decimal | None:
    if valor is None or valor == "" or isinstance(valor, bool):
        return None
    if isinstance(valor, int | float):
        return Decimal(repr(float(valor))).quantize(_CENTAVO)
    if isinstance(valor, str):
        try:
            return Decimal(valor.strip().replace(".", "").replace(",", ".")).quantize(_CENTAVO)
        except InvalidOperation:
            return None
    return None


def _abrir_xls(conteudo: bytes) -> list[list[object]]:
    import olefile
    import xlrd

    try:
        livro = xlrd.open_workbook(file_contents=conteudo)
        planilha = livro.sheet_by_index(0)
    except xlrd.biffh.XLRDError:
        # Alguns .xls do Domínio trazem a posição da planilha errada no cabeçalho. Procuro o
        # registro de início da planilha (BOF, tipo 0x0010) no fluxo e uso essa posição.
        try:
            fluxo = olefile.OleFileIO(io.BytesIO(conteudo)).openstream("Workbook").read()
            livro = xlrd.open_workbook(file_contents=fluxo, on_demand=True)
            livro._sh_abs_posn = _inicios_de_planilha(fluxo)  # type: ignore[attr-defined]  # noqa: SLF001
            planilha = livro.get_sheet(0)
        except Exception as erro:
            raise ArquivoInvalido("Não consegui abrir este arquivo .xls.") from erro
    return [list(planilha.row_values(i)) for i in range(planilha.nrows)]


def _inicios_de_planilha(fluxo: bytes) -> list[int]:
    posicao, inicios = 0, []
    while posicao + 4 <= len(fluxo):
        tipo, tamanho = struct.unpack_from("<HH", fluxo, posicao)
        if (
            tipo == 0x0809
            and tamanho >= 4
            and struct.unpack_from("<H", fluxo, posicao + 6)[0] == 0x10
        ):
            inicios.append(posicao)
        posicao += 4 + tamanho
    return inicios


def _abrir_xlsx(conteudo: bytes) -> list[list[object]]:
    from openpyxl import load_workbook

    try:
        planilha = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True).worksheets[0]
        return [list(linha) for linha in planilha.iter_rows(values_only=True)]
    except Exception as erro:
        raise ArquivoInvalido("Não consegui abrir este arquivo .xlsx.") from erro


def ler_balancete(conteudo: bytes, nome_do_arquivo: str = "balancete") -> Balancete:
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ArquivoInvalido("O arquivo é grande demais para um balancete.")
    if conteudo[:2] == b"PK":
        linhas = _abrir_xlsx(conteudo)
    elif conteudo[:4] == b"\xd0\xcf\x11\xe0":
        linhas = _abrir_xls(conteudo)
    else:
        raise ArquivoInvalido("Envie o balancete em Excel (.xls ou .xlsx).")
    return ler_linhas(linhas, nome_do_arquivo)


def ler_linhas(linhas: Sequence[Sequence[object]], fonte: str = "balancete") -> Balancete:
    """Lê um balancete já em linhas e colunas (a planilha aberta)."""
    empresa, cnpj, periodo = "", "", None
    inicio_da_tabela = None
    for i, linha in enumerate(linhas):
        texto = [str(c).strip() for c in linha if c not in (None, "")]
        if not texto:
            continue
        rotulo = _sem_acento(texto[0]).rstrip(":")
        if rotulo == "EMPRESA" and len(texto) > 1:
            empresa = texto[1]
        elif rotulo in ("C.N.P.J.", "CNPJ") and len(texto) > 1:
            achado = _CNPJ.search(texto[1])
            cnpj = re.sub(r"\D", "", achado.group()) if achado else ""
        elif rotulo in ("PERIODO", "PERÍODO") and len(texto) > 1:
            periodo = _PERIODO.search(texto[1])
        elif rotulo == "CODIGO":
            inicio_da_tabela = i + 1
            colunas = _colunas(linha)
            break
    if not empresa or len(cnpj) != 14 or periodo is None or inicio_da_tabela is None:
        raise ArquivoInvalido(
            "Não reconheci o balancete: faltam empresa, CNPJ, período ou o cabeçalho da tabela."
        )
    d1, m1, a1, d2, m2, a2 = (int(x) for x in periodo.groups())
    try:
        inicio, fim = date(a1, m1, d1), date(a2, m2, d2)
    except ValueError as erro:
        raise ArquivoInvalido("O período do balancete não é uma data válida.") from erro

    contas: list[Conta] = []
    avisos: list[str] = []
    for i in range(inicio_da_tabela, len(linhas)):
        conta = _conta(linhas[i], i + 1, colunas)
        if conta is not None:
            contas.append(conta)
    if not contas:
        raise ArquivoInvalido("O balancete não tem nenhuma conta.")
    avisos += _conferir_saldos(contas)
    receita, compras, folha = _identificar(contas, fonte, avisos)
    return Balancete(empresa, cnpj, inicio, fim, contas, receita, compras, folha, avisos)


def _colunas(cabecalho: Sequence[object]) -> dict[str, int]:
    nomes = {"CODIGO": "codigo", "DESCRICAO DA CONTA": "nome", "SALDO ANTERIOR": "anterior",
             "DEBITO": "debito", "CREDITO": "credito", "SALDO ATUAL": "atual"}  # fmt: skip
    achadas = {
        nomes[_sem_acento(str(c))]: i
        for i, c in enumerate(cabecalho)
        if _sem_acento(str(c)) in nomes
    }
    if len(achadas) != len(nomes):
        faltam = ", ".join(sorted(set(nomes.values()) - set(achadas)))
        raise ArquivoInvalido(f"O cabeçalho do balancete não tem as colunas: {faltam}.")
    return achadas


def _conta(linha: Sequence[object], numero: int, col: dict[str, int]) -> Conta | None:
    def celula(nome: str) -> object:
        return linha[col[nome]] if col[nome] < len(linha) else None

    codigo, nome = celula("codigo"), celula("nome")
    if codigo in (None, "") or not isinstance(nome, str) or not nome.strip():
        return None  # rodapé, assinaturas, linhas em branco
    valores = [_decimal(celula(c)) for c in ("anterior", "debito", "credito", "atual")]
    if any(v is None for v in valores):
        raise ArquivoInvalido(f"Linha {numero}: valor que não é número na conta {nome.strip()}.")
    anterior, debito, credito, atual = (v for v in valores if v is not None)
    codigo_texto = (
        str(int(codigo)) if isinstance(codigo, float) and codigo.is_integer() else str(codigo)
    )
    nivel = (len(nome) - len(nome.lstrip(" "))) // _ESPACOS_POR_NIVEL
    return Conta(codigo_texto, nome.strip(), nivel, anterior, debito, credito, atual, numero)


def _conferir_saldos(contas: list[Conta]) -> list[str]:
    return [
        f"Linha {c.linha} ({c.nome}): saldo anterior + débito - crédito não dá o saldo atual."
        for c in contas
        if c.saldo_anterior + c.debito - c.credito != c.saldo_atual
    ]


def _sem_ancestral_igual(contas: list[Conta], alvo: Sequence[Conta]) -> list[Conta]:
    """Mantém só a conta mais alta de cada ramo, para não somar pai e filho."""
    escolhidas: list[Conta] = []
    ids = {c.linha for c in alvo}
    nivel_pai: int | None = None
    for c in contas:
        if nivel_pai is not None and c.nivel > nivel_pai:
            continue
        nivel_pai = None
        if c.linha in ids:
            escolhidas.append(c)
            nivel_pai = c.nivel
    return escolhidas


def _identificar(contas: list[Conta], fonte: str, avisos: list[str]) -> tuple[Valor | None, ...]:
    def achar(prefixo: str, nome_exato: bool = False) -> list[Conta]:
        def casa(nome: str) -> bool:
            limpo = _sem_acento(nome)
            return limpo == prefixo if nome_exato else limpo.startswith(prefixo)

        achadas = [c for c in contas if casa(c.nome)]
        return _sem_ancestral_igual(contas, achadas)

    def origem(grupo: Sequence[Conta]) -> str:
        partes = ", ".join(f"linha {c.linha} (conta {c.codigo} {c.nome})" for c in grupo)
        return f"{fonte}: {partes}"

    receita = achar("RECEITA BRUTA DE VENDAS E SERVICOS")
    receita_valor = (
        Valor(sum((c.credito - c.debito for c in receita), Decimal(0)), origem(receita))
        if receita
        else None
    )
    folha = achar("DESPESAS COM PESSOAL", nome_exato=True)
    folha_valor = (
        Valor(
            sum((c.debito - c.credito for c in folha), Decimal(0)),
            origem(folha),
            aproximado=True,
            nota="Despesas com pessoal do mês. A folha oficial está no extrato do PGDAS-D.",
        )
        if folha
        else None
    )
    estoque = achar("MERCADORIAS, PRODUTOS E INSUMOS", nome_exato=True)
    compras_valor = (
        Valor(
            sum((c.debito for c in estoque), Decimal(0)),
            origem(estoque),
            aproximado=True,
            nota="Entradas do mês no estoque. O balancete não separa compras com crédito.",
        )
        if estoque
        else None
    )
    for rotulo, valor in (
        ("receita", receita_valor),
        ("compras", compras_valor),
        ("folha", folha_valor),
    ):
        if valor is None:
            avisos.append(f"Não achei a conta de {rotulo} neste balancete.")
    return receita_valor, compras_valor, folha_valor
