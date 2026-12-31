"""Lê os relatórios salvos no Domínio (balancete, razão e plano de contas) em Excel ou texto.

O balancete em Excel com as colunas do Domínio é lido por `leitores.balancete`, conferido com
arquivos reais. ATENÇÃO: nos outros casos (razão, plano de contas e balancete em texto ou com
outras colunas) o leiaute é suposto. O leitor reconhece as colunas pelo nome do cabeçalho (sem
acento nem caixa) e aceita as linhas de cabeçalho do relatório (empresa, CNPJ, período) acima da
tabela. Ao chegar um arquivo real, os sinônimos de `_COLUNAS` e os padrões de `_CNPJ`/`_PERIODO`
são o que se ajusta.
"""

import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from leitores.balancete import Balancete, ler_balancete, ler_linhas
from leitores.erros import ArquivoInvalido
from leitores.planilha import abrir_planilha, achar_cnpj

TIPOS = ("balancete", "razao", "plano")
MAX_BYTES = 50 * 1024 * 1024
MAX_LINHAS = 200_000
MAX_ERROS = 50
_CENTAVO = Decimal("0.01")

# Cada coluna aceita estes nomes de cabeçalho (já normalizados).
_COLUNAS: dict[str, tuple[str, ...]] = {
    "codigo": ("codigo", "cod", "conta", "codigo da conta", "classificacao"),
    "nome": ("descricao", "nome", "nome da conta", "descricao da conta", "historico"),
    "debito": ("debito", "debitos", "movimento debito", "valor debito"),
    "credito": ("credito", "creditos", "movimento credito", "valor credito"),
    "data": ("data", "data do lancamento", "dt lancamento"),
    "conta_debito": ("conta debito", "conta debitada", "debitar", "deb"),
    "conta_credito": ("conta credito", "conta creditada", "creditar", "cred"),
    "valor": ("valor", "valor do lancamento"),
}
_COLUNAS_DO_DOMINIO = {
    "codigo", "descricao da conta", "saldo anterior", "debito", "credito", "saldo atual",
}  # fmt: skip
_CNPJ = re.compile(r"(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})")
_PERIODO = re.compile(
    r"(\d{2})/(\d{2})/(\d{4})\s*(?:a|à|ate|até|-)\s*(\d{2})/(\d{2})/(\d{4})", re.IGNORECASE
)
_COMPETENCIA = re.compile(
    r"(?:compet[eê]ncia|per[ií]odo|m[eê]s)\D{0,5}(\d{2})/(\d{4})", re.IGNORECASE
)
_EMPRESA = re.compile(r"(?:empresa|raz[aã]o social)\s*[:\-]\s*(.+)", re.IGNORECASE)


@dataclass(frozen=True)
class ErroDeLinha:
    linha: int  # a linha do arquivo, como o usuário vê no Excel ou no editor de texto
    motivo: str


@dataclass
class RelatorioDominio:
    tipo: str
    cnpj: str | None = None
    empresa: str | None = None
    inicio: date | None = None
    fim: date | None = None
    linhas: int = 0
    total_debito: Decimal = Decimal(0)
    total_credito: Decimal = Decimal(0)
    erros: list[ErroDeLinha] = field(default_factory=list)

    @property
    def competencia(self) -> date | None:
        return self.inicio.replace(day=1) if self.inicio else None

    @property
    def fechado(self) -> bool:
        return self.total_debito == self.total_credito


def _sem_acento(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto)
    return (
        re.sub(r"\s+", " ", "".join(c for c in base if not unicodedata.combining(c)))
        .strip()
        .lower()
    )


def _dinheiro(valor: Any) -> Decimal:
    """Aceita número do Excel ou texto brasileiro ("1.234,56"). Vazio vale zero."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return Decimal(0)
    if isinstance(valor, bool):
        raise ValueError
    if isinstance(valor, int | float | Decimal):
        numero = Decimal(str(valor))
    else:
        texto = str(valor).strip().replace("R$", "").replace(" ", "")
        negativo = texto.startswith("(") and texto.endswith(")") or texto.endswith("-")
        texto = texto.strip("()-")
        if "," in texto:
            texto = texto.replace(".", "").replace(",", ".")
        elif texto.count(".") > 1:
            texto = texto.replace(".", "")
        try:
            numero = Decimal(texto)
        except InvalidOperation:
            raise ValueError from None
        numero = -numero if negativo else numero
    if not numero.is_finite():
        raise ValueError
    return numero.quantize(_CENTAVO)


def _celulas_xlsx(conteudo: bytes) -> list[list[Any]]:
    from openpyxl import load_workbook  # noqa: PLC0415 - só carrega quando há Excel

    try:
        pasta = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    except Exception:
        raise ArquivoInvalido("O arquivo Excel está corrompido ou protegido por senha") from None
    try:
        planilha = pasta.worksheets[0]
        linhas: list[list[Any]] = []
        for linha in planilha.iter_rows(values_only=True):
            linhas.append(list(linha))
            if len(linhas) > MAX_LINHAS:
                raise ArquivoInvalido("O relatório tem mais linhas do que o app lê")
        return linhas
    finally:
        pasta.close()


def _celulas_texto(conteudo: bytes) -> list[list[Any]]:
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = conteudo.decode("cp1252", errors="replace")
    linhas = texto.splitlines()
    if len(linhas) > MAX_LINHAS:
        raise ArquivoInvalido("O relatório tem mais linhas do que o app lê")
    amostra = "\n".join(linhas[:50])
    separador = max(("|", ";", "\t"), key=amostra.count)
    if amostra.count(separador) == 0:
        raise ArquivoInvalido(
            "Não encontrei colunas no texto. Salve com as colunas separadas por ponto e vírgula, "
            "tabulação ou barra"
        )
    return [[c.strip() for c in linha.strip("|").split(separador)] for linha in linhas]


def _como_texto(c: Any) -> str:
    return "" if c is None else str(c).strip()


def _cabecalho(linhas: list[list[Any]]) -> tuple[int, dict[str, int]]:
    """O cabeçalho é a primeira linha com código e nome da conta, ou com data e valor."""
    for i, linha in enumerate(linhas):
        nomes = [_sem_acento(_como_texto(c)) for c in linha]
        achadas = {
            campo: nomes.index(s)
            for campo, sinonimos in _COLUNAS.items()
            for s in sinonimos
            if s in nomes
        }
        if ("codigo" in achadas and "nome" in achadas) or {"data", "valor"} <= achadas.keys():
            return i, achadas
    raise ArquivoInvalido(
        "Não encontrei o cabeçalho da tabela (código e descrição da conta, ou data e valor)"
    )


def _identificacao(linhas: list[list[Any]], relatorio: RelatorioDominio) -> None:
    for linha in linhas:
        texto = " ".join(_como_texto(c) for c in linha if c is not None)
        if relatorio.cnpj is None and (m := _CNPJ.search(texto)):
            relatorio.cnpj = re.sub(r"\D", "", m.group(1))
        if relatorio.cnpj is None and "cnpj" in _sem_acento(texto).replace(".", ""):
            relatorio.cnpj = achar_cnpj(texto)  # o CNPJ novo pode ter letras
        if relatorio.empresa is None and (m := _EMPRESA.search(texto)):
            relatorio.empresa = re.split(r"\s{2,}|\s*CNPJ", m.group(1))[0].strip() or None
        if relatorio.inicio is None:
            if m := _PERIODO.search(texto):
                try:
                    relatorio.inicio = date(int(m[3]), int(m[2]), int(m[1]))
                    relatorio.fim = date(int(m[6]), int(m[5]), int(m[4]))
                except ValueError:
                    pass
            elif m := _COMPETENCIA.search(texto):
                try:
                    relatorio.inicio = date(int(m[2]), int(m[1]), 1)
                except ValueError:
                    pass


def _erro(r: RelatorioDominio, linha: int, motivo: str) -> None:
    if len(r.erros) < MAX_ERROS:
        r.erros.append(ErroDeLinha(linha, motivo))


def _pegar(linha: list[Any], colunas: dict[str, int], campo: str) -> Any:
    i = colunas.get(campo)
    return linha[i] if i is not None and i < len(linha) else None


def _ler_balancete(
    linhas: list[list[Any]], inicio: int, colunas: dict[str, int], r: RelatorioDominio
) -> None:
    if "debito" not in colunas or "credito" not in colunas:
        raise ArquivoInvalido("O balancete precisa das colunas Débito e Crédito")
    contas: list[tuple[int, str, Decimal, Decimal]] = []
    for n, linha in enumerate(linhas[inicio + 1 :], start=inicio + 2):
        codigo = _como_texto(_pegar(linha, colunas, "codigo"))
        if not codigo and not any(_como_texto(c) for c in linha):
            continue
        if not codigo or _sem_acento(codigo).startswith("total"):
            continue  # total e linhas de rodapé não são contas
        try:
            debito = _dinheiro(_pegar(linha, colunas, "debito"))
            credito = _dinheiro(_pegar(linha, colunas, "credito"))
        except ValueError:
            _erro(r, n, f"Valor inválido na conta {codigo}: débito ou crédito não é um número")
            continue
        if debito < 0 or credito < 0:
            _erro(r, n, f"A conta {codigo} tem valor negativo em débito ou crédito")
            continue
        contas.append((n, codigo, debito, credito))
    repetidas = {c for _, c, _, _ in contas if sum(1 for _, x, _, _ in contas if x == c) > 1}
    for n, codigo, _, _ in contas:
        if codigo in repetidas:
            _erro(r, n, f"A conta {codigo} aparece mais de uma vez")
    codigos = [c for _, c, _, _ in contas]
    # Conta sintética (que soma as filhas) não entra na soma, senão tudo contaria em dobro.
    for _, codigo, debito, credito in contas:
        if not any(o != codigo and o.startswith(codigo) for o in codigos):
            r.total_debito += debito
            r.total_credito += credito
    r.linhas = len(contas)


def _no_formato_do_dominio(linhas: list[list[Any]]) -> bool:
    return any({_sem_acento(_como_texto(c)) for c in x} >= _COLUNAS_DO_DOMINIO for x in linhas[:50])


def _balancete_do_dominio(lido: Balancete) -> RelatorioDominio:
    """O mesmo leitor da importação de clientes: o nível vem do recuo, não do código da conta."""
    topo = [c for c in lido.contas if c.nivel == 0]
    r = RelatorioDominio(
        tipo="balancete",
        cnpj=lido.cnpj,
        empresa=lido.empresa,
        inicio=lido.inicio,
        fim=lido.fim,
        linhas=len(lido.contas),
        total_debito=sum((c.debito for c in topo), Decimal(0)),
        total_credito=sum((c.credito for c in topo), Decimal(0)),
    )
    for c in lido.contas:
        if c.saldo_anterior + c.debito - c.credito != c.saldo_atual:
            _erro(r, c.linha, f"{c.nome}: saldo anterior + débito - crédito não dá o saldo atual")
    return r


def _ler_razao(
    linhas: list[list[Any]], inicio: int, colunas: dict[str, int], r: RelatorioDominio
) -> None:
    if not {"conta_debito", "conta_credito", "valor"} <= colunas.keys():
        raise ArquivoInvalido(
            "O razão precisa das colunas Data, Conta débito, Conta crédito e Valor"
        )
    for n, linha in enumerate(linhas[inicio + 1 :], start=inicio + 2):
        if not any(_como_texto(c) for c in linha):
            continue
        deb = _como_texto(_pegar(linha, colunas, "conta_debito"))
        cre = _como_texto(_pegar(linha, colunas, "conta_credito"))
        try:
            valor = _dinheiro(_pegar(linha, colunas, "valor"))
        except ValueError:
            _erro(r, n, "O valor do lançamento não é um número")
            continue
        if not deb or not cre:
            _erro(r, n, "Lançamento sem conta de débito ou de crédito")
            continue
        if valor <= 0:
            _erro(r, n, "O valor do lançamento precisa ser maior que zero")
            continue
        r.linhas += 1
        r.total_debito += valor
        r.total_credito += valor


def _ler_plano(
    linhas: list[list[Any]], inicio: int, colunas: dict[str, int], r: RelatorioDominio
) -> None:
    vistos: set[str] = set()
    for n, linha in enumerate(linhas[inicio + 1 :], start=inicio + 2):
        codigo = _como_texto(_pegar(linha, colunas, "codigo"))
        nome = _como_texto(_pegar(linha, colunas, "nome"))
        if not codigo and not nome:
            continue
        if not codigo or not nome:
            _erro(r, n, "Conta sem código ou sem nome")
        elif codigo in vistos:
            _erro(r, n, f"O código {codigo} aparece mais de uma vez")
        else:
            r.linhas += 1
        vistos.add(codigo)


def ler_relatorio(nome: str, conteudo: bytes, tipo: str) -> RelatorioDominio:
    """Lê um relatório do tipo pedido. Levanta `ArquivoInvalido` com a mensagem para o usuário."""
    if tipo not in TIPOS:
        raise ArquivoInvalido("Tipo de relatório desconhecido")
    if not conteudo:
        raise ArquivoInvalido("O arquivo está vazio")
    if len(conteudo) > MAX_BYTES:
        raise ArquivoInvalido("O arquivo passa de 50 MB")
    sufixo = nome.lower().rsplit(".", 1)[-1] if "." in nome else ""
    if sufixo == "pdf" or conteudo.startswith(b"%PDF"):
        if tipo == "balancete":
            return _balancete_do_dominio(ler_balancete(conteudo, nome))
        raise ArquivoInvalido("O app ainda não lê este relatório em PDF. Salve em Excel ou texto")
    excel = True
    if conteudo.startswith(b"PK"):
        linhas = _celulas_xlsx(conteudo)
    elif conteudo.startswith(b"\xd0\xcf\x11\xe0"):
        linhas = abrir_planilha(conteudo, "o relatório")
    elif sufixo in ("txt", "csv", "tsv", "prn"):
        linhas, excel = _celulas_texto(conteudo), False
    else:
        raise ArquivoInvalido("Formato não aceito. Envie Excel (.xls, .xlsx) ou texto (.txt, .csv)")
    if tipo == "balancete" and excel and _no_formato_do_dominio(linhas):
        return _balancete_do_dominio(ler_linhas(linhas, nome))
    inicio, colunas = _cabecalho(linhas)
    relatorio = RelatorioDominio(tipo=tipo)
    _identificacao(linhas[:inicio], relatorio)
    if tipo == "balancete":
        _ler_balancete(linhas, inicio, colunas, relatorio)
    elif tipo == "razao":
        _ler_razao(linhas, inicio, colunas, relatorio)
    else:
        if "codigo" not in colunas or "nome" not in colunas:
            raise ArquivoInvalido("O plano de contas precisa das colunas Código e Nome")
        _ler_plano(linhas, inicio, colunas, relatorio)
    if relatorio.linhas == 0 and not relatorio.erros:
        raise ArquivoInvalido("O relatório não tem nenhuma linha de dados")
    return relatorio
