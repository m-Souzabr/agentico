"""Leitor de balancete (Excel .xls ou .xlsx, ou PDF, como o Domínio gera).

Lê as contas como estão, confere que cada linha fecha (saldo anterior + débito - crédito = saldo
atual) e identifica receita, compras e folha do mês. Não calcula imposto nenhum e não usa IA.

Convenção de sinal do arquivo: saldo devedor positivo, credor negativo. Débito e crédito do mês
vêm sempre positivos.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from leitores.erros import ArquivoInvalido
from leitores.pdf import e_pdf, linhas_do_pdf
from leitores.planilha import abrir_planilha, achar_cnpj, decimal, sem_acento

TAMANHO_MAXIMO = 10 * 1024 * 1024
_PERIODO = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s*-\s*(\d{2})/(\d{2})/(\d{4})")
_ESPACOS_POR_NIVEL = 3  # o Domínio recua 3 espaços por nível da conta
_CABECALHO = (
    "Código", "Descrição da conta", "Saldo Anterior", "Débito", "Crédito", "Saldo Atual",
)  # fmt: skip
_VALOR_PDF = re.compile(r"^-?\d{1,3}(\.\d{3})*,\d{2}\s?[DC]?$")
_RECEITA = "RECEITA BRUTA DE VENDAS E SERVICOS"
_OUTRAS_RECEITAS = ("OUTRAS RECEITAS", "RECEITAS DIVERSAS")
_FINANCEIRAS = ("JUROS", "RENDIMENTO", "APLICAC")  # o nome já diz que não é venda
AVISO_ENCERRAMENTO = (
    "A receita veio zerada pelo encerramento do ano. No Domínio, emita de novo o balancete"
    " com a opção Desconsiderar zeramento."
)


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
    cnpj: str | None  # sem CNPJ no arquivo, quem importa diz de quem é
    inicio: date
    fim: date
    contas: list[Conta]
    receita: Valor | None
    compras: Valor | None
    folha: Valor | None
    avisos: list[str] = field(default_factory=list)  # o que não foi achado ou não fecha
    duvidas: list[Conta] = field(default_factory=list)  # o nome não diz se é venda
    zerado_pelo_encerramento: bool = False
    fecha: bool = True  # cada conta e o total de débitos e créditos conferem


def ler_balancete(conteudo: bytes, nome_do_arquivo: str = "balancete") -> Balancete:
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ArquivoInvalido("O arquivo é grande demais para um balancete.")
    if e_pdf(conteudo):
        return _ler_pdf(conteudo, nome_do_arquivo)
    linhas = abrir_planilha(conteudo, "o balancete")
    return ler_linhas(linhas, nome_do_arquivo)


def _ler_pdf(conteudo: bytes, fonte: str) -> Balancete:
    """Monta a mesma tabela do Excel. O nível da conta vem da posição do nome na página."""
    linhas: list[list[object]] = []
    recuos: list[float] = []
    contas: list[tuple[int, float]] = []  # posição em `linhas` e recuo
    for linha in linhas_do_pdf(conteudo):
        textos = [p.texto for p in linha]
        valores = textos[-4:]
        if len(linha) >= 6 and textos[0].isdigit() and all(_VALOR_PDF.match(v) for v in valores):
            nome = linha[-5]  # com a opção Classificação, há mais uma coluna antes do nome
            if not contas:
                linhas.append(list(_CABECALHO))
            contas.append((len(linhas), nome.x0))
            linhas.append([textos[0], nome.texto, *valores])
            if all(abs(nome.x0 - r) > 1 for r in recuos):
                recuos.append(nome.x0)
        elif contas or sem_acento(textos[0]).startswith("CODIGO"):
            linhas.append([])  # cabeçalho repetido em cada página, resumo e assinaturas
        else:
            linhas.append(list(textos))
    recuos.sort()
    for i, x in contas:
        nivel = next(n for n, r in enumerate(recuos) if abs(x - r) <= 1)
        linhas[i][1] = " " * (_ESPACOS_POR_NIVEL * nivel) + str(linhas[i][1])
    if not contas:
        raise ArquivoInvalido("Não reconheci a tabela deste balancete em PDF. Envie em Excel.")
    balancete = ler_linhas(linhas, fonte)
    if (conta := _soma_errada(balancete.contas)) is not None:
        raise ArquivoInvalido(
            f"Não consegui ler este PDF com segurança: a conta {conta.codigo} {conta.nome} não é a"
            " soma das contas dela. Envie o balancete em Excel."
        )
    return balancete


def _soma_errada(contas: list[Conta]) -> Conta | None:
    """A primeira conta que não é a soma das filhas: sinal de linha perdida ou nível trocado."""
    for i, mae in enumerate(contas):
        filhas = []
        for c in contas[i + 1 :]:
            if c.nivel <= mae.nivel:
                break
            if c.nivel == mae.nivel + 1:
                filhas.append(c)
        soma = [sum(v, Decimal(0)) for v in zip(*(_numeros(c) for c in filhas), strict=True)]
        if filhas and soma != _numeros(mae):
            return mae
    return None


def _numeros(c: Conta) -> list[Decimal]:
    return [c.saldo_anterior, c.debito, c.credito, c.saldo_atual]


def ler_linhas(linhas: Sequence[Sequence[object]], fonte: str = "balancete") -> Balancete:
    """Lê um balancete já em linhas e colunas (a planilha aberta)."""
    empresa, periodo = "", None
    cnpj: str | None = None
    inicio_da_tabela = None
    for i, linha in enumerate(linhas):
        texto = [str(c).strip() for c in linha if c not in (None, "")]
        if not texto:
            continue
        rotulo = sem_acento(texto[0]).rstrip(":")
        if rotulo == "EMPRESA" and len(texto) > 1:
            empresa = texto[1]
        elif rotulo in ("C.N.P.J.", "CNPJ") and len(texto) > 1:
            cnpj = achar_cnpj(texto[1])
        elif rotulo in ("PERIODO", "PERÍODO") and len(texto) > 1:
            periodo = _PERIODO.search(texto[1])
        elif rotulo == "CODIGO":
            inicio_da_tabela = i + 1
            colunas = _colunas(linha)
            break
    if not empresa or periodo is None or inicio_da_tabela is None:
        raise ArquivoInvalido(
            "Não reconheci o balancete: faltam empresa, período ou o cabeçalho da tabela."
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
    problemas = _conferir_saldos(contas)
    avisos += problemas
    zerado = _zerado_pelo_encerramento(contas)
    receita, compras, folha = _identificar(contas, fonte, avisos, zerado)
    if zerado:
        avisos.append(AVISO_ENCERRAMENTO)
    return Balancete(
        empresa=empresa,
        cnpj=cnpj,
        inicio=inicio,
        fim=fim,
        contas=contas,
        receita=receita,
        compras=compras,
        folha=folha,
        avisos=avisos,
        duvidas=_contas_duvidosas(contas),
        zerado_pelo_encerramento=zerado,
        fecha=not problemas,
    )


def _colunas(cabecalho: Sequence[object]) -> dict[str, int]:
    nomes = {"CODIGO": "codigo", "DESCRICAO DA CONTA": "nome", "SALDO ANTERIOR": "anterior",
             "DEBITO": "debito", "CREDITO": "credito", "SALDO ATUAL": "atual"}  # fmt: skip
    achadas = {
        nomes[sem_acento(str(c))]: i for i, c in enumerate(cabecalho) if sem_acento(str(c)) in nomes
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
    valores = [decimal(celula(c)) for c in ("anterior", "debito", "credito", "atual")]
    if any(v is None for v in valores):
        raise ArquivoInvalido(f"Linha {numero}: valor que não é número na conta {nome.strip()}.")
    anterior, debito, credito, atual = (v for v in valores if v is not None)
    codigo_texto = (
        str(int(codigo)) if isinstance(codigo, float) and codigo.is_integer() else str(codigo)
    )
    nivel = (len(nome) - len(nome.lstrip(" "))) // _ESPACOS_POR_NIVEL
    return Conta(codigo_texto, nome.strip(), nivel, anterior, debito, credito, atual, numero)


def _conferir_saldos(contas: list[Conta]) -> list[str]:
    problemas = [
        f"Linha {c.linha} ({c.nome}): saldo anterior + débito - crédito não dá o saldo atual."
        for c in contas
        if c.saldo_anterior + c.debito - c.credito != c.saldo_atual
    ]
    topo = [c for c in contas if c.nivel == 0]
    if sum(c.debito for c in topo) != sum(c.credito for c in topo):
        problemas.append("O balancete não fecha: o total de débitos é diferente do de créditos.")
    return problemas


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


def _achar(contas: list[Conta], prefixo: str, nome_exato: bool = False) -> list[Conta]:
    def casa(nome: str) -> bool:
        limpo = sem_acento(nome)
        return limpo == prefixo if nome_exato else limpo.startswith(prefixo)

    return _sem_ancestral_igual(contas, [c for c in contas if casa(c.nome)])


def _zerado_pelo_encerramento(contas: list[Conta]) -> bool:
    """O encerramento do ano debita toda a receita acumulada e deixa a conta com saldo zero."""
    receita = _achar(contas, _RECEITA)
    return any(c.debito > 0 and c.saldo_atual == 0 for c in receita)


def _contas_duvidosas(contas: list[Conta]) -> list[Conta]:
    """Contas de "outras receitas" com movimento no mês cujo nome não diz se é venda."""
    duvidas: list[Conta] = []
    grupo: int | None = None  # nível do grupo de outras receitas em que estamos
    for i, c in enumerate(contas):
        if grupo is not None and c.nivel <= grupo:
            grupo = None
        nome = sem_acento(c.nome)
        if grupo is None and nome.startswith(_OUTRAS_RECEITAS):
            grupo = c.nivel
        tem_filhas = i + 1 < len(contas) and contas[i + 1].nivel > c.nivel
        if grupo is None or tem_filhas or c.credito == c.debito:
            continue
        if not any(p in nome for p in _FINANCEIRAS):
            duvidas.append(c)
    return duvidas


def _identificar(
    contas: list[Conta], fonte: str, avisos: list[str], zerado: bool
) -> tuple[Valor | None, ...]:

    def origem(grupo: Sequence[Conta]) -> str:
        partes = ", ".join(f"linha {c.linha} (conta {c.codigo} {c.nome})" for c in grupo)
        return f"{fonte}: {partes}"

    receita = _achar(contas, _RECEITA)
    receita_valor = (
        Valor(sum((c.credito - c.debito for c in receita), Decimal(0)), origem(receita))
        if receita
        else None
    )
    folha = _achar(contas, "DESPESAS COM PESSOAL", nome_exato=True)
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
    estoque = _achar(contas, "MERCADORIAS, PRODUTOS E INSUMOS", nome_exato=True)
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
    if zerado:  # o lançamento de encerramento mistura o ano inteiro no movimento do mês
        return None, compras_valor, None
    return receita_valor, compras_valor, folha_valor
