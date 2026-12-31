"""Lê a planilha de regras fiscais (CSV) e cadastra o que falta, sempre sem revisão.

A planilha é um dado: ela não mora neste repositório. O contador responsável confere cada regra
com a norma e a marca como revisada no painel; antes disso o app não usa nenhuma.
"""

import csv
import io
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

import psycopg
from banco import abrir_sessao
from banco.autenticacao import Usuario
from banco.regras import cadastrar_regra

COLUNAS = (
    "tributo", "chave", "valor", "unidade", "vigencia_inicio", "vigencia_fim", "norma", "descricao",
)  # fmt: skip
OBRIGATORIAS = tuple(c for c in COLUNAS if c != "vigencia_fim")
UNIDADES = ("percentual", "reais", "fator")


class PlanilhaInvalida(ValueError):
    """Traz todos os problemas de uma vez, com o número da linha. Nada foi gravado."""


@dataclass(frozen=True)
class LinhaDeRegra:
    tributo: str
    chave: str
    valor: Decimal
    unidade: str
    vigencia_inicio: date
    vigencia_fim: date | None
    norma: str
    descricao: str

    def __str__(self) -> str:
        return f"{self.tributo} / {self.chave} a partir de {self.vigencia_inicio:%d/%m/%Y}"


@dataclass(frozen=True)
class Importacao:
    cadastradas: list[LinhaDeRegra]
    ja_existiam: list[LinhaDeRegra]
    diferentes: list[LinhaDeRegra]  # mesma regra e mesmo início, mas outro conteúdo no banco


def _valor(texto: str) -> Decimal:
    # Ponto é recusado: "1.650" tanto pode ser 1,65 quanto mil seiscentos e cinquenta.
    if not re.fullmatch(r"\d{1,12}(,\d{1,8})?", texto):
        raise ValueError(f"valor {texto!r}: use só números e vírgula, como 7,6")
    return Decimal(texto.replace(",", "."))


def _data(texto: str) -> date:
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date()
    except ValueError:
        raise ValueError(f"data {texto!r}: use dia/mês/ano, como 01/03/2027") from None


def _linha(campos: dict[str, str]) -> LinhaDeRegra:
    vazias = [c for c in OBRIGATORIAS if not campos[c]]
    if vazias:
        raise ValueError(f"falta preencher {', '.join(vazias)}")
    if campos["unidade"] not in UNIDADES:
        raise ValueError(f"unidade {campos['unidade']!r}: use {', '.join(UNIDADES)}")
    inicio = _data(campos["vigencia_inicio"])
    fim = _data(campos["vigencia_fim"]) if campos["vigencia_fim"] else None
    if fim and fim < inicio:
        raise ValueError("o fim da vigência é antes do início")
    return LinhaDeRegra(
        campos["tributo"].upper(), campos["chave"], _valor(campos["valor"]), campos["unidade"],
        inicio, fim, campos["norma"], campos["descricao"],
    )  # fmt: skip


def ler_planilha(conteudo: bytes) -> list[LinhaDeRegra]:
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise PlanilhaInvalida('O arquivo não está em UTF-8: no Excel, salve como "CSV UTF-8"') from None
    leitor = csv.DictReader(io.StringIO(texto, newline=""), delimiter=";")
    if tuple(leitor.fieldnames or ()) != COLUNAS:
        raise PlanilhaInvalida(f"A primeira linha precisa ser: {';'.join(COLUNAS)}")
    linhas: list[LinhaDeRegra] = []
    erros: list[str] = []
    vistas: set[tuple[str, str, date]] = set()
    for bruta in leitor:
        numero = leitor.line_num
        if None in bruta or None in bruta.values():
            erros.append(f"linha {numero}: número de colunas diferente do cabeçalho")
            continue
        try:
            linha = _linha({c: v.strip() for c, v in bruta.items()})
        except ValueError as erro:
            erros.append(f"linha {numero}: {erro}")
            continue
        identidade = (linha.tributo, linha.chave, linha.vigencia_inicio)
        if identidade in vistas:
            erros.append(f"linha {numero}: {linha} está repetida")
        vistas.add(identidade)
        linhas.append(linha)
    if not linhas and not erros:
        erros.append("a planilha não tem nenhuma regra")
    if erros:
        raise PlanilhaInvalida("\n".join(erros))
    return linhas


def importar_regras(
    conexao: psycopg.Connection, usuario: Usuario, linhas: Sequence[LinhaDeRegra]
) -> Importacao:
    """Cadastra as regras gerais que faltam. Nunca altera nem revisa uma regra que já existe."""
    resultado = Importacao([], [], [])
    with abrir_sessao(conexao, usuario.escritorio_id):
        for linha in linhas:
            existentes = conexao.execute(
                "SELECT valor, unidade, vigencia_fim, norma, descricao FROM regra"
                " WHERE escritorio_id = %s AND cliente_id IS NULL"
                " AND tributo = %s AND chave = %s AND vigencia_inicio = %s",
                (usuario.escritorio_id, linha.tributo, linha.chave, linha.vigencia_inicio),
            ).fetchall()
            conteudo = (linha.valor, linha.unidade, linha.vigencia_fim, linha.norma, linha.descricao)
            if conteudo in existentes:
                resultado.ja_existiam.append(linha)
            elif existentes:
                resultado.diferentes.append(linha)
            else:
                cadastrar_regra(
                    conexao, usuario, tributo=linha.tributo, chave=linha.chave, valor=linha.valor,
                    unidade=linha.unidade, norma=linha.norma, descricao=linha.descricao,
                    vigencia_inicio=linha.vigencia_inicio, vigencia_fim=linha.vigencia_fim,
                )  # fmt: skip
                resultado.cadastradas.append(linha)
    return resultado
