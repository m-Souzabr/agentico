"""Artefatos .md versionados: análises que o agente só reutiliza se aprovadas e válidas."""

import json
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

import psycopg

from banco.autenticacao import Acao, Usuario, exigir
from banco.escritorio import Logo
from banco.normas import verificar_citacoes
from banco.regras import Regra
from banco.sessao import abrir_sessao


class ArtefatoInvalido(Exception):
    pass


@dataclass(frozen=True)
class Artefato:
    id: UUID
    grupo_id: UUID
    versao: int
    cliente_id: UUID
    titulo: str
    conteudo_md: str
    competencia: date | None
    fontes: list[str]
    validade: date | None
    estado: str
    aprovado_por: UUID | None
    aprovado_em: datetime | None
    versoes_regras: list[str]


_BASE = (
    "SELECT a.id, a.grupo_id, a.versao, a.cliente_id, a.titulo, a.conteudo_md, a.competencia,"
    " a.fontes, a.validade, a.estado, a.aprovado_por, a.aprovado_em,"
    " COALESCE((SELECT array_agg(ar.versao_regra ORDER BY ar.tributo, ar.chave)"
    "  FROM artefato_regra ar WHERE ar.artefato_id = a.id), '{}') AS versoes_regras"
    " FROM artefato a"
)


def _artefato(linha: tuple[object, ...]) -> Artefato:
    return Artefato(*linha)  # type: ignore[arg-type]


def criar_artefato(  # noqa: PLR0913
    conexao: psycopg.Connection,
    usuario: Usuario,
    *,
    cliente_id: UUID,
    titulo: str,
    conteudo_md: str,
    competencia: date,
    fontes: list[str],
    regras: list[Regra],
    validade: date | None = None,
    execucao_id: UUID | None = None,
    grupo_id: UUID | None = None,
    normas: list[str] | None = None,
    andamento_id: UUID | None = None,
) -> Artefato:
    """Cria um rascunho. Com `grupo_id`, é uma nova versão de uma análise existente."""
    if competencia.day != 1:
        raise ArtefatoInvalido("A competência é sempre o primeiro dia do mês")
    if not fontes:
        raise ArtefatoInvalido("Todo artefato precisa citar ao menos uma fonte")
    if normas:  # norma só se cita se estiver na base, com vigência na competência
        verificar_citacoes(conexao, normas, competencia)
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        if grupo_id is None:
            versao = 1
        else:
            linha = conexao.execute(
                "SELECT max(versao) FROM artefato WHERE grupo_id = %s", (grupo_id,)
            ).fetchone()
            if linha is None or linha[0] is None:
                raise ArtefatoInvalido("Grupo de artefato inexistente")
            versao = linha[0] + 1
        novo = conexao.execute(
            "INSERT INTO artefato (escritorio_id, cliente_id, execucao_id, grupo_id, versao,"
            " titulo, conteudo_md, competencia, fontes, validade, andamento_id)"
            " VALUES (%s, %s, %s, COALESCE(%s, gen_random_uuid()), %s, %s, %s, %s, %s, %s, %s)"
            " RETURNING id",
            (
                usuario.escritorio_id, cliente_id, execucao_id, grupo_id, versao, titulo,
                conteudo_md, competencia, json.dumps(fontes), validade,
                andamento_id,
            ),
        ).fetchone()  # fmt: skip
        assert novo is not None
        for regra in regras:
            conexao.execute(
                "INSERT INTO artefato_regra (artefato_id, regra_id, escritorio_id, cliente_id,"
                " tributo, chave, versao_regra) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    novo[0], regra.id, usuario.escritorio_id, cliente_id, regra.tributo,
                    regra.chave, regra.versao,
                ),
            )  # fmt: skip
    return obter_artefato(conexao, usuario, novo[0], cliente_id)


def obter_artefato(
    conexao: psycopg.Connection, usuario: Usuario, artefato_id: UUID, cliente_id: UUID | None = None
) -> Artefato:
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        linha = conexao.execute(_BASE + " WHERE a.id = %s", (artefato_id,)).fetchone()
    if linha is None:
        raise ArtefatoInvalido(f"Artefato {artefato_id} não encontrado")
    return _artefato(linha)


def aprovar_artefato(conexao: psycopg.Connection, usuario: Usuario, artefato_id: UUID) -> Artefato:
    """Só o contador responsável aprova. A versão anterior aprovada passa a 'substituido'."""
    exigir(usuario, Acao.APROVAR)
    atual = obter_artefato(conexao, usuario, artefato_id)
    if atual.estado != "rascunho":
        raise ArtefatoInvalido(f"Só rascunho pode ser aprovado (estado: {atual.estado})")
    with abrir_sessao(conexao, usuario.escritorio_id, atual.cliente_id):
        conexao.execute(
            "INSERT INTO aprovacao (escritorio_id, cliente_id, artefato_id, usuario_id, decisao)"
            " VALUES (%s, %s, %s, %s, 'aprovado')",
            (usuario.escritorio_id, atual.cliente_id, artefato_id, usuario.id),
        )
        conexao.execute(
            "UPDATE artefato SET estado = 'substituido'"
            " WHERE grupo_id = %s AND id <> %s AND estado IN ('aprovado', 'revisar')",
            (atual.grupo_id, artefato_id),
        )
        conexao.execute(
            "UPDATE artefato SET estado = 'aprovado', aprovado_por = %s, aprovado_em = now()"
            " WHERE id = %s",
            (usuario.id, artefato_id),
        )
    return obter_artefato(conexao, usuario, artefato_id)


def publicar_do_andamento(  # noqa: PLR0913
    conexao: psycopg.Connection,
    usuario: Usuario,
    *,
    andamento_id: UUID,
    cliente_id: UUID,
    titulo: str,
    conteudo_md: str,
    competencia: date,
    fontes: list[str],
    regras: list[Regra],
    validade: date | None,
) -> Artefato:
    """O parecer de um workflow aprovado. Aprovar de novo o mesmo andamento gera nova versão."""
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        anterior = conexao.execute(
            "SELECT grupo_id FROM artefato WHERE andamento_id = %s LIMIT 1", (andamento_id,)
        ).fetchone()
    novo = criar_artefato(
        conexao, usuario, cliente_id=cliente_id, titulo=titulo, conteudo_md=conteudo_md,
        competencia=competencia, fontes=fontes, regras=regras, validade=validade,
        grupo_id=anterior[0] if anterior else None, andamento_id=andamento_id,
    )  # fmt: skip
    return aprovar_artefato(conexao, usuario, novo.id)


def artefatos_reutilizaveis(
    conexao: psycopg.Connection,
    usuario: Usuario,
    cliente_id: UUID,
    hoje: date,
    competencia: date | None = None,
) -> list[Artefato]:
    """Só o que está aprovado e dentro da validade. Rascunho, 'revisar' e vencido ficam de fora."""
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        linhas = conexao.execute(
            _BASE + " WHERE a.estado = 'aprovado' AND (a.validade IS NULL OR a.validade >= %s)"
            " AND (%s::date IS NULL OR a.competencia = %s) ORDER BY a.criado_em, a.versao",
            (hoje, competencia, competencia),
        ).fetchall()
    return [_artefato(linha) for linha in linhas]


def exportar_md(conexao: psycopg.Connection, usuario: Usuario, artefato: Artefato) -> str:
    """Arquivo .md com cabeçalho (cliente, competência, fontes, regras, aprovador, validade)."""
    with abrir_sessao(conexao, usuario.escritorio_id, artefato.cliente_id):
        cli = conexao.execute(
            "SELECT nome FROM cliente WHERE id = %s", (artefato.cliente_id,)
        ).fetchone()
        aprovador = None
        if artefato.aprovado_por:
            linha = conexao.execute(
                "SELECT nome FROM usuario WHERE id = %s", (artefato.aprovado_por,)
            ).fetchone()
            aprovador = linha[0] if linha else None

    def q(valor: object) -> str:
        return json.dumps(valor, ensure_ascii=False, default=str)

    competencia = artefato.competencia.strftime("%Y-%m") if artefato.competencia else None
    cabecalho = [
        "---",
        f"titulo: {q(artefato.titulo)}",
        f"cliente: {q(cli[0] if cli else None)}",
        f"cliente_id: {q(str(artefato.cliente_id))}",
        f"competencia: {q(competencia)}",
        f"fontes: {q(artefato.fontes)}",
        f"versao_das_regras: {q(artefato.versoes_regras)}",
        f"versao: {artefato.versao}",
        f"estado: {q(artefato.estado)}",
        f"aprovador: {q(aprovador)}",
        f"aprovado_em: {q(artefato.aprovado_em.isoformat() if artefato.aprovado_em else None)}",
        f"validade: {q(artefato.validade.isoformat() if artefato.validade else None)}",
        "---",
        "",
    ]
    return "\n".join(cabecalho) + artefato.conteudo_md.rstrip("\n") + "\n"


@dataclass(frozen=True)
class ParecerResumo:
    id: UUID
    cliente_id: UUID
    cliente_nome: str
    titulo: str
    competencia: date | None
    validade: date | None
    estado: str
    aprovado_em: datetime | None
    versao: int


@dataclass(frozen=True)
class Parecer:
    artefato: Artefato
    cliente_nome: str
    aprovador_nome: str | None
    versoes: list[tuple[UUID, int, str]]
    regras: list[tuple[str, str, str]]
    cliente_cnpj: str | None = None
    escritorio_nome: str = ""
    logo: Logo | None = None
    aprovador_crc: str | None = None


def _like(texto: str) -> str:
    escapado = texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escapado}%"


def listar_pareceres(
    conexao: psycopg.Connection, usuario: Usuario, busca: str | None = None
) -> list[ParecerResumo]:
    """Pareceres em vigor (aprovados ou marcados para revisar) de todos os clientes do escritório.

    Os que pedem revisão vêm primeiro. Rascunhos e versões substituídas ficam de fora.
    """
    termo = " ".join((busca or "").split())
    with abrir_sessao(conexao, usuario.escritorio_id):
        linhas = conexao.execute(
            "SELECT a.id, a.cliente_id, c.nome, a.titulo, a.competencia, a.validade, a.estado,"
            " a.aprovado_em, a.versao FROM artefato a JOIN cliente c ON c.id = a.cliente_id"
            " WHERE a.estado IN ('aprovado', 'revisar')"
            " AND (%s = '' OR a.titulo ILIKE %s OR c.nome ILIKE %s)"
            " ORDER BY (a.estado = 'revisar') DESC, a.aprovado_em DESC, lower(a.titulo)",
            (termo, _like(termo), _like(termo)),
        ).fetchall()
    return [ParecerResumo(*linha) for linha in linhas]


def obter_parecer(conexao: psycopg.Connection, usuario: Usuario, artefato_id: UUID) -> Parecer:
    """Parecer com cliente, aprovador e histórico de versões. Rascunho não é parecer."""
    artefato = obter_artefato(conexao, usuario, artefato_id)
    if artefato.estado == "rascunho":
        raise ArtefatoInvalido(f"Artefato {artefato_id} não encontrado")
    with abrir_sessao(conexao, usuario.escritorio_id, artefato.cliente_id):
        cli = conexao.execute(
            "SELECT c.nome, c.cnpj, e.nome, e.logo, e.logo_tipo FROM cliente c"
            " JOIN escritorio e ON e.id = c.escritorio_id"
            " WHERE c.id = %s",
            (artefato.cliente_id,),
        ).fetchone()
        aprovador = crc = None
        if artefato.aprovado_por:
            linha = conexao.execute(
                "SELECT nome, crc FROM usuario WHERE id = %s", (artefato.aprovado_por,)
            ).fetchone()
            aprovador, crc = linha or (None, None)
        versoes = conexao.execute(
            "SELECT id, versao, estado FROM artefato WHERE grupo_id = %s AND estado <> 'rascunho'"
            " ORDER BY versao DESC",
            (artefato.grupo_id,),
        ).fetchall()
        regras = conexao.execute(
            "SELECT tributo, chave, versao_regra FROM artefato_regra WHERE artefato_id = %s"
            " ORDER BY tributo, chave",
            (artefato.id,),
        ).fetchall()
    return Parecer(
        artefato,
        cli[0] if cli else "",
        aprovador,
        [tuple(v) for v in versoes],
        [tuple(r) for r in regras],
        cli[1] if cli else None,
        cli[2] if cli else "",
        Logo(cli[3], cli[4]) if cli and cli[3] else None,
        crc,
    )
