"""Leitor da relação de empresas do Domínio (Excel ou PDF).

ATENÇÃO: ainda não recebemos uma relação real. As colunas são achadas pelo nome do cabeçalho; ao
chegar o arquivo, o que se ajusta são os nomes de `_COLUNAS` e as palavras de `_regime`.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from leitores.erros import ArquivoInvalido
from leitores.pdf import Linha, Pedaco, e_pdf, linhas_do_pdf
from leitores.planilha import abrir_planilha, achar_cnpj, sem_acento

TAMANHO_MAXIMO = 10 * 1024 * 1024
_COLUNAS = {
    "cnpj": ("CNPJ", "C.N.P.J.", "CNPJ/CPF", "CPF/CNPJ", "INSCRICAO", "CNPJ/CPF/CEI"),
    "nome": ("RAZAO SOCIAL", "NOME", "EMPRESA", "NOME DA EMPRESA", "NOME EMPRESARIAL"),
    "regime": ("REGIME", "REGIME TRIBUTARIO", "TRIBUTACAO", "REGIME DE TRIBUTACAO",
               "FORMA DE TRIBUTACAO", "REGIME FEDERAL"),
    "situacao": ("SITUACAO", "STATUS", "SITUACAO DA EMPRESA"),
}  # fmt: skip
_FECHADAS = ("BAIXAD", "INATIV", "ENCERRAD", "SUSPENS", "TRANSFERID")


@dataclass(frozen=True)
class EmpresaLida:
    cnpj: str
    nome: str
    regime: str | None  # simples | presumido | real; None quando o relatório não diz
    situacao: str
    ativa: bool
    linha: int


@dataclass(frozen=True)
class RelacaoDeEmpresas:
    empresas: list[EmpresaLida]
    avisos: list[str] = field(default_factory=list)


def ler_relacao_de_empresas(conteudo: bytes) -> RelacaoDeEmpresas:
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ArquivoInvalido("O arquivo é grande demais para uma relação de empresas.")
    if e_pdf(conteudo):
        relacao = ler_linhas_de_empresas(_colunas_do_pdf(linhas_do_pdf(conteudo)))
        relacao.avisos.append("A relação foi lida de um PDF: confira os nomes e os regimes.")
        return relacao
    return ler_linhas_de_empresas(abrir_planilha(conteudo, "a relação de empresas"))


def _colunas_do_pdf(linhas: list[Linha]) -> list[list[object]]:
    """Põe cada texto na coluna do cabeçalho mais próxima dele na página."""
    inicio, _ = _cabecalho([[p.texto for p in linha] for linha in linhas])
    titulos = linhas[inicio - 1]

    def coluna(p: Pedaco) -> int:
        def distancia(i: int) -> tuple[float, float]:
            t = titulos[i]
            return max(t.x0 - p.x1, p.x0 - t.x1, 0.0), abs(t.x0 - p.x0)

        return min(range(len(titulos)), key=distancia)

    saida: list[list[object]] = [[t.texto for t in titulos]]
    for linha in linhas[inicio:]:
        celulas = [""] * len(titulos)
        for p in linha:
            i = coluna(p)
            celulas[i] = f"{celulas[i]} {p.texto}".strip()
        if celulas != [t.texto for t in titulos]:  # o cabeçalho se repete em cada página
            saida.append(list(celulas))
    return saida


def ler_linhas_de_empresas(linhas: Sequence[Sequence[object]]) -> RelacaoDeEmpresas:
    inicio, col = _cabecalho(linhas)
    empresas: dict[str, EmpresaLida] = {}
    avisos: list[str] = []
    for i in range(inicio, len(linhas)):
        nome = _texto(linhas[i], col["nome"])
        inscricao = _texto(linhas[i], col["cnpj"])
        if not nome or not inscricao:
            continue  # rodapé, totais e linhas em branco
        if inscricao.isdigit() and 11 < len(inscricao) < 14:
            inscricao = inscricao.zfill(14)  # o Excel come os zeros à esquerda
        cnpj = achar_cnpj(inscricao)
        if cnpj is None:
            avisos.append(f"Linha {i + 1} ({nome}): sem CNPJ, não entra.")
            continue
        if cnpj in empresas:
            avisos.append(f"Linha {i + 1} ({nome}): CNPJ repetido no relatório.")
            continue
        regime_texto = _texto(linhas[i], col.get("regime"))
        regime = _regime(regime_texto)
        if regime_texto and regime is None:
            avisos.append(f"Linha {i + 1} ({nome}): não reconheci o regime «{regime_texto}».")
        situacao = _texto(linhas[i], col.get("situacao"))
        ativa = not any(p in sem_acento(situacao) for p in _FECHADAS)
        empresas[cnpj] = EmpresaLida(cnpj, nome, regime, situacao, ativa, i + 1)
    if not empresas:
        raise ArquivoInvalido("Não achei nenhuma empresa com CNPJ neste arquivo.")
    if "regime" not in col:
        avisos.append("O relatório não traz o regime: informe em cada empresa.")
    return RelacaoDeEmpresas(list(empresas.values()), avisos)


def _cabecalho(linhas: Sequence[Sequence[object]]) -> tuple[int, dict[str, int]]:
    for i, linha in enumerate(linhas[:50]):
        col: dict[str, int] = {}
        for j, celula in enumerate(linha):
            rotulo = sem_acento(str(celula or "")).rstrip(":")
            for campo, nomes in _COLUNAS.items():
                if rotulo in nomes:
                    col.setdefault(campo, j)
        if "cnpj" in col and "nome" in col:
            return i + 1, col
    raise ArquivoInvalido("Não reconheci a relação de empresas: faltam as colunas CNPJ e nome.")


def _texto(linha: Sequence[object], coluna: int | None) -> str:
    if coluna is None or coluna >= len(linha):
        return ""
    valor = linha[coluna]
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return " ".join(str(valor).split()) if valor is not None else ""


def _regime(texto: str) -> str | None:
    limpo = sem_acento(texto)
    nomes = {"SIMPLES": "simples", "PRESUMIDO": "presumido", "REAL": "real"}
    achados = [regime for palavra, regime in nomes.items() if palavra in limpo]
    return achados[0] if len(achados) == 1 else None
