"""Base de normas: só se cita o que está na base, com fonte oficial e vigência."""

import re
from dataclasses import dataclass
from datetime import date
from uuid import UUID

import psycopg


class NormaInvalida(ValueError):
    pass


class CitacaoBloqueada(Exception):
    """Alguma citação não existe na base ou não vale na data."""

    def __init__(self, problemas: list[str]) -> None:
        super().__init__("; ".join(problemas))
        self.problemas = problemas


@dataclass(frozen=True)
class Norma:
    id: UUID
    rotulo: str
    ementa: str
    fonte_url: str
    vigencia_inicio: date
    vigencia_fim: date | None


@dataclass(frozen=True)
class Trecho:
    norma: str
    referencia: str
    trecho: str
    fonte_url: str
    vigencia_inicio: date
    vigencia_fim: date | None


_CITACAO = re.compile(
    r"^\s*([A-Za-zÀ-ú]+)\s*(?:n[º°o.]*\s*)?(\d+(?:\.\d{3})*)\s*/\s*(\d{4})\s*(?:,\s*(.+?))?\s*$"
)


def rotulo(tipo: str, numero: str, ano: int) -> str:
    return f"{tipo} {numero}/{ano}"


def normalizar_referencia(referencia: str) -> str:
    """'art. 9º, § 1º' e 'Art 9, §1' viram a mesma chave."""
    texto = referencia.lower().replace("º", "").replace("°", "").replace("§", "par")
    texto = texto.replace("parágrafo único", "paru").replace("paragrafo unico", "paru")
    return re.sub(r"[^a-z0-9]", "", texto)


def separar_citacao(citacao: str) -> tuple[str, str, int, str | None]:
    """'LC 214/2025, art. 9º' -> ('LC', '214', 2025, 'art. 9º')."""
    m = _CITACAO.match(citacao)
    if not m:
        raise NormaInvalida(f"Citação fora do formato 'LC 214/2025, art. 9º': {citacao!r}")
    tipo, numero, ano, dispositivo = m.groups()
    return tipo.upper(), numero.replace(".", ""), int(ano), dispositivo


def cadastrar_norma(  # noqa: PLR0913
    conexao: psycopg.Connection,
    *,
    tipo: str,
    numero: str,
    ano: int,
    ementa: str,
    fonte_url: str,
    vigencia_inicio: date,
    vigencia_fim: date | None = None,
) -> UUID:
    """Carga feita pelo dono do banco, nunca pelo app. A fonte precisa ser https."""
    linha = conexao.execute(
        "INSERT INTO norma (tipo, numero, ano, ementa, fonte_url, vigencia_inicio, vigencia_fim)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (tipo.upper().strip(), numero.replace(".", ""), ano, ementa, fonte_url, vigencia_inicio,
         vigencia_fim),
    ).fetchone()  # fmt: skip
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


def cadastrar_dispositivo(  # noqa: PLR0913
    conexao: psycopg.Connection,
    norma_id: UUID,
    *,
    referencia: str,
    texto: str,
    fonte_url: str,
    vigencia_inicio: date,
    vigencia_fim: date | None = None,
) -> UUID:
    chave = normalizar_referencia(referencia)
    if not chave:
        raise NormaInvalida("Referência do dispositivo inválida")
    linha = conexao.execute(
        "INSERT INTO dispositivo (norma_id, referencia, referencia_norm, texto, fonte_url,"
        " vigencia_inicio, vigencia_fim) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (norma_id, referencia.strip(), chave, texto, fonte_url, vigencia_inicio, vigencia_fim),
    ).fetchone()
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


def listar_normas(conexao: psycopg.Connection) -> list[Norma]:
    linhas = conexao.execute(
        "SELECT id, tipo, numero, ano, ementa, fonte_url, vigencia_inicio, vigencia_fim"
        " FROM norma ORDER BY ano, tipo, numero::int"
    ).fetchall()
    return [Norma(r[0], rotulo(r[1], r[2], r[3]), *r[4:]) for r in linhas]


def buscar(conexao: psycopg.Connection, consulta: str, em: date, limite: int = 10) -> list[Trecho]:
    """Busca por texto (sem depender de acento) só entre dispositivos vigentes em `em`."""
    consulta = consulta.strip()
    if not consulta:
        return []
    # Primeiro quem tem todas as palavras; uma pergunta inteira raramente tem, e vale qualquer uma.
    return _buscar(conexao, consulta, em, limite, "&") or _buscar(
        conexao, consulta, em, limite, "|"
    )


def _buscar(
    conexao: psycopg.Connection, consulta: str, em: date, limite: int, ligacao: str
) -> list[Trecho]:
    linhas = conexao.execute(
        "SELECT n.tipo, n.numero, n.ano, d.referencia,"
        " ts_headline('portuguese', d.texto, q.consulta,"
        "   'MaxWords=40, MinWords=15, ShortWord=2'),"
        " d.fonte_url, d.vigencia_inicio, d.vigencia_fim"
        " FROM dispositivo d JOIN norma n ON n.id = d.norma_id,"
        " LATERAL (SELECT replace(plainto_tsquery('portuguese', f_unaccent(%s))::text,"
        "   '&', %s)::tsquery AS consulta) q"
        " WHERE d.busca @@ q.consulta"
        "   AND d.vigencia_inicio <= %s AND (d.vigencia_fim IS NULL OR d.vigencia_fim >= %s)"
        "   AND n.vigencia_inicio <= %s AND (n.vigencia_fim IS NULL OR n.vigencia_fim >= %s)"
        " ORDER BY ts_rank(d.busca, q.consulta) DESC, n.ano, n.tipo, n.numero, d.referencia_norm"
        " LIMIT %s",
        (consulta, ligacao, em, em, em, em, max(1, min(limite, 50))),
    ).fetchall()
    return [Trecho(rotulo(r[0], r[1], r[2]), *r[3:]) for r in linhas]


def dispositivo_citado(conexao: psycopg.Connection, citacao: str) -> tuple[str, str]:
    """Texto e fonte oficial de uma citação já verificada, para mostrar ao lado da resposta."""
    tipo, numero, ano, dispositivo = separar_citacao(citacao)
    linha = conexao.execute(
        "SELECT coalesce(d.texto, n.ementa), coalesce(d.fonte_url, n.fonte_url) FROM norma n"
        " LEFT JOIN dispositivo d ON d.norma_id = n.id AND d.referencia_norm = %s"
        " WHERE n.tipo = %s AND n.numero = %s AND n.ano = %s",
        (normalizar_referencia(dispositivo or ""), tipo, numero, ano),
    ).fetchone()
    if linha is None:
        raise NormaInvalida(f"{citacao}: a norma não está na base")
    return linha[0], linha[1]


def verificar_citacoes(conexao: psycopg.Connection, citacoes: list[str], em: date) -> None:
    """Bloqueia (CitacaoBloqueada) a citação que não está na base ou não vale em `em`."""
    problemas: list[str] = []
    for citacao in citacoes:
        try:
            tipo, numero, ano, dispositivo = separar_citacao(citacao)
        except NormaInvalida as erro:
            problemas.append(str(erro))
            continue
        norma = conexao.execute(
            "SELECT id, vigencia_inicio, vigencia_fim FROM norma"
            " WHERE tipo = %s AND numero = %s AND ano = %s",
            (tipo, numero, ano),
        ).fetchone()
        if norma is None:
            problemas.append(f"{citacao}: a norma não está na base")
            continue
        if not _vale(norma[1], norma[2], em):
            problemas.append(f"{citacao}: a norma não estava em vigor em {em:%d/%m/%Y}")
            continue
        if dispositivo is None:
            continue
        disp = conexao.execute(
            "SELECT vigencia_inicio, vigencia_fim FROM dispositivo"
            " WHERE norma_id = %s AND referencia_norm = %s",
            (norma[0], normalizar_referencia(dispositivo)),
        ).fetchone()
        if disp is None:
            problemas.append(f"{citacao}: o dispositivo não está na base")
        elif not _vale(disp[0], disp[1], em):
            problemas.append(f"{citacao}: o dispositivo não estava em vigor em {em:%d/%m/%Y}")
    if problemas:
        raise CitacaoBloqueada(problemas)


def _vale(inicio: date, fim: date | None, em: date) -> bool:
    return inicio <= em and (fim is None or em <= fim)
