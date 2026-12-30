"""API HTTP sobre os módulos do banco. Autenticação por token no cabeçalho Authorization."""

import time
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

import psycopg
from banco.armazenamento import Armazenamento
from banco.artefatos import ArtefatoInvalido, exportar_md, listar_pareceres, obter_parecer
from banco.autenticacao import (
    CredenciaisInvalidas,
    PermissaoNegada,
    Usuario,
    entrar,
    sair,
    validar_sessao,
)
from banco.clientes import Cliente, ClienteInvalido, criar_cliente, listar_clientes, obter_cliente
from banco.documentos import (
    TAMANHO_MAXIMO,
    DocumentoInvalido,
    DocumentoNaoEncontrado,
    enviar_documento,
    ler_documento,
    listar_documentos,
)
from banco.normas import buscar as buscar_normas
from banco.normas import listar_normas
from banco.notas import listar_notas
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from api.importacao import importar

MAX_ARQUIVOS_IMPORTACAO = 200
MAX_BYTES_IMPORTACAO = 300 * 1024 * 1024
TIPOS_DE_DOCUMENTO = ("balancete", "xml", "sped", "razao", "outro")


@dataclass
class Configuracao:
    conectar: Callable[[], psycopg.Connection]
    armazenamento: Armazenamento
    max_falhas_login: int = 5
    janela_login_s: int = 300
    relogio: Callable[[], float] = time.monotonic
    hoje: Callable[[], date] = lambda: datetime.now(ZoneInfo("America/Sao_Paulo")).date()


class Credenciais(BaseModel):
    email: str = Field(max_length=200)
    senha: str = Field(max_length=200)


class NovoCliente(BaseModel):
    nome: str = Field(max_length=200)
    cnpj: str = Field(max_length=40)
    regime: str | None = None


def _cliente(c: Cliente) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "nome": c.nome,
        "cnpj": c.cnpj,
        "regime": c.regime,
        "n_documentos": c.n_documentos,
        "ultima_competencia": c.ultima_competencia.isoformat() if c.ultima_competencia else None,
        "tem_balancete": c.tem_balancete,
        "tem_xml": c.tem_xml,
        "dados_faltando": c.dados_faltando,
        "proximo_passo": c.proximo_passo,
    }


def criar_app(config: Configuracao) -> FastAPI:
    app = FastAPI(title="Agentico", docs_url=None, redoc_url=None, openapi_url=None)
    falhas: dict[str, list[float]] = defaultdict(list)

    def conexao() -> Iterator[psycopg.Connection]:
        con = config.conectar()
        try:
            con.execute("SET ROLE agentico_app")
            con.commit()
            yield con
        finally:
            con.close()

    Con = Annotated[psycopg.Connection, Depends(conexao)]

    def token(authorization: Annotated[str | None, Header()] = None) -> str:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(401, "Entre para continuar")
        return authorization[7:].strip()

    Token = Annotated[str, Depends(token)]

    def usuario(con: Con, tok: Token) -> Usuario:
        encontrado = validar_sessao(con, tok)
        if encontrado is None:
            raise HTTPException(401, "Sessão expirada. Entre de novo")
        return encontrado

    Eu = Annotated[Usuario, Depends(usuario)]

    @app.exception_handler(PermissaoNegada)
    async def _negada(_req: Any, erro: PermissaoNegada) -> Response:
        return Response(status_code=403, content=str(erro))

    @app.post("/login")
    def login(dados: Credenciais, con: Con) -> dict[str, Any]:
        chave = dados.email.strip().lower()
        agora = config.relogio()
        recentes = [t for t in falhas[chave] if agora - t < config.janela_login_s]
        falhas[chave] = recentes
        if len(recentes) >= config.max_falhas_login:
            raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos")
        try:
            aberta = entrar(con, dados.email, dados.senha)
        except CredenciaisInvalidas:
            falhas[chave].append(agora)
            raise HTTPException(401, "E-mail ou senha incorretos") from None
        falhas.pop(chave, None)
        u = aberta.usuario
        return {
            "token": aberta.token,
            "usuario": {"id": str(u.id), "nome": u.nome, "email": u.email, "papel": u.papel.value},
        }

    @app.post("/logout", status_code=204)
    def logout(con: Con, tok: Token) -> None:
        sair(con, tok)

    @app.get("/eu")
    def eu(u: Eu) -> dict[str, str]:
        return {"id": str(u.id), "nome": u.nome, "email": u.email, "papel": u.papel.value}

    @app.get("/clientes")
    def clientes(con: Con, u: Eu, busca: str | None = None) -> list[dict[str, Any]]:
        return [_cliente(c) for c in listar_clientes(con, u, busca)]

    @app.post("/clientes", status_code=201)
    def novo_cliente(dados: NovoCliente, con: Con, u: Eu) -> dict[str, Any]:
        try:
            cid = criar_cliente(con, u, nome=dados.nome, cnpj=dados.cnpj, regime=dados.regime)
        except ClienteInvalido as erro:
            raise HTTPException(422, str(erro)) from None
        con.commit()
        criado = obter_cliente(con, u, cid)
        assert criado is not None
        return _cliente(criado)

    @app.get("/clientes/{cliente_id}")
    def cliente(cliente_id: UUID, con: Con, u: Eu) -> dict[str, Any]:
        encontrado = obter_cliente(con, u, cliente_id)
        if encontrado is None:
            raise HTTPException(404, "Cliente não encontrado")
        return _cliente(encontrado)

    @app.get("/clientes/{cliente_id}/documentos")
    def documentos(cliente_id: UUID, con: Con, u: Eu) -> list[dict[str, Any]]:
        if obter_cliente(con, u, cliente_id) is None:
            raise HTTPException(404, "Cliente não encontrado")
        grupos: dict[date, list[dict[str, Any]]] = {}
        for d in listar_documentos(con, u, cliente_id):
            grupos.setdefault(d.competencia, []).append(
                {"id": str(d.id), "nome": d.nome, "tipo": d.tipo, "tamanho_bytes": d.tamanho_bytes}
            )
        return [
            {"competencia": c.isoformat(), "documentos": docs}
            for c, docs in sorted(grupos.items(), reverse=True)
        ]

    @app.post("/clientes/{cliente_id}/documentos", status_code=201)
    def enviar(
        cliente_id: UUID,
        con: Con,
        u: Eu,
        arquivo: Annotated[UploadFile, File()],
        competencia: Annotated[str, Form()],
        tipo: Annotated[str, Form()],
    ) -> dict[str, Any]:
        if obter_cliente(con, u, cliente_id) is None:
            raise HTTPException(404, "Cliente não encontrado")
        if tipo not in TIPOS_DE_DOCUMENTO:
            raise HTTPException(422, "Tipo de arquivo inválido")
        try:
            mes = date.fromisoformat(f"{competencia}-01")
        except ValueError:
            raise HTTPException(422, "Competência inválida: use AAAA-MM") from None
        conteudo = arquivo.file.read(TAMANHO_MAXIMO + 1)
        try:
            doc = enviar_documento(
                con, config.armazenamento, u, cliente_id=cliente_id, competencia=mes,
                nome=arquivo.filename or "", tipo=tipo, conteudo=conteudo,
            )  # fmt: skip
        except DocumentoInvalido as erro:
            con.rollback()
            raise HTTPException(422, str(erro)) from None
        con.commit()
        return {"id": str(doc.id), "nome": doc.nome, "hash_sha256": doc.hash_sha256}

    @app.get("/clientes/{cliente_id}/documentos/{documento_id}/arquivo")
    def baixar(cliente_id: UUID, documento_id: UUID, con: Con, u: Eu) -> Response:
        try:
            conteudo = ler_documento(con, config.armazenamento, u, documento_id, cliente_id)
        except DocumentoNaoEncontrado:
            raise HTTPException(404, "Arquivo não encontrado") from None
        return Response(
            conteudo,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="{documento_id}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.post("/clientes/{cliente_id}/importacao")
    def importacao(
        cliente_id: UUID, con: Con, u: Eu, arquivos: Annotated[list[UploadFile], File()]
    ) -> dict[str, Any]:
        if obter_cliente(con, u, cliente_id) is None:
            raise HTTPException(404, "Cliente não encontrado")
        if not arquivos or len(arquivos) > MAX_ARQUIVOS_IMPORTACAO:
            raise HTTPException(422, f"Envie de 1 a {MAX_ARQUIVOS_IMPORTACAO} arquivos por vez")
        lidos: list[tuple[str, bytes]] = []
        total = 0
        for a in arquivos:
            dados = a.file.read(TAMANHO_MAXIMO + 1)
            total += len(dados)
            if total > MAX_BYTES_IMPORTACAO:
                raise HTTPException(413, "Os arquivos passam de 300 MB no total")
            lidos.append((a.filename or "sem-nome", dados))
        return importar(con, config.armazenamento, u, cliente_id, lidos)

    @app.get("/clientes/{cliente_id}/notas")
    def notas(cliente_id: UUID, con: Con, u: Eu) -> list[dict[str, Any]]:
        if obter_cliente(con, u, cliente_id) is None:
            raise HTTPException(404, "Cliente não encontrado")
        return [
            {
                "id": str(n.id), "chave": n.chave, "modelo": n.modelo, "numero": n.numero,
                "emissao": n.emissao.isoformat(), "saida": n.saida, "situacao": n.situacao,
                "itens": n.n_itens, "total_nota": str(n.total_nota) if n.total_nota is not None else None,
                "divergencias": n.n_divergencias,
            }
            for n in listar_notas(con, u, cliente_id)
        ]  # fmt: skip

    @app.get("/normas")
    def normas(con: Con, _u: Eu) -> list[dict[str, Any]]:
        return [
            {"norma": n.rotulo, "ementa": n.ementa, "fonte_url": n.fonte_url,
             "vigencia_inicio": n.vigencia_inicio.isoformat(),
             "vigencia_fim": n.vigencia_fim.isoformat() if n.vigencia_fim else None}
            for n in listar_normas(con)
        ]  # fmt: skip

    @app.get("/normas/busca")
    def busca_de_normas(
        con: Con, _u: Eu, q: Annotated[str, Query(max_length=200)], em: date | None = None
    ) -> list[dict[str, Any]]:
        """Só devolve dispositivos vigentes na data (hoje, se não vier), com a fonte oficial."""
        return [
            {"norma": t.norma, "referencia": t.referencia, "trecho": t.trecho,
             "fonte_url": t.fonte_url, "vigencia_inicio": t.vigencia_inicio.isoformat(),
             "vigencia_fim": t.vigencia_fim.isoformat() if t.vigencia_fim else None}
            for t in buscar_normas(con, q, em or config.hoje())
        ]  # fmt: skip

    @app.get("/pareceres")
    def pareceres(con: Con, u: Eu, busca: str | None = None) -> list[dict[str, Any]]:
        hoje = config.hoje()
        return [
            {
                "id": str(p.id),
                "cliente_id": str(p.cliente_id),
                "cliente_nome": p.cliente_nome,
                "titulo": p.titulo,
                "competencia": p.competencia.isoformat() if p.competencia else None,
                "validade": p.validade.isoformat() if p.validade else None,
                "vencido": bool(p.validade and p.validade < hoje),
                "estado": p.estado,
                "aprovado_em": p.aprovado_em.isoformat() if p.aprovado_em else None,
                "versao": p.versao,
            }
            for p in listar_pareceres(con, u, busca)
        ]

    def _parecer(con: psycopg.Connection, u: Usuario, parecer_id: UUID) -> Any:
        try:
            return obter_parecer(con, u, parecer_id)
        except ArtefatoInvalido:
            raise HTTPException(404, "Parecer não encontrado") from None

    @app.get("/pareceres/{parecer_id}")
    def parecer(parecer_id: UUID, con: Con, u: Eu) -> dict[str, Any]:
        p = _parecer(con, u, parecer_id)
        a = p.artefato
        return {
            "id": str(a.id),
            "titulo": a.titulo,
            "cliente_id": str(a.cliente_id),
            "cliente_nome": p.cliente_nome,
            "competencia": a.competencia.isoformat() if a.competencia else None,
            "estado": a.estado,
            "versao": a.versao,
            "conteudo_md": a.conteudo_md,
            "fontes": a.fontes,
            "regras": [{"tributo": t, "chave": c, "versao": v} for t, c, v in p.regras],
            "aprovador": p.aprovador_nome,
            "aprovado_em": a.aprovado_em.isoformat() if a.aprovado_em else None,
            "validade": a.validade.isoformat() if a.validade else None,
            "vencido": bool(a.validade and a.validade < config.hoje()),
            "versoes": [{"id": str(i), "versao": v, "estado": e} for i, v, e in p.versoes],
        }

    @app.get("/pareceres/{parecer_id}/arquivo")
    def parecer_md(parecer_id: UUID, con: Con, u: Eu) -> Response:
        p = _parecer(con, u, parecer_id)
        return Response(
            exportar_md(con, u, p.artefato),
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="parecer-{p.artefato.id}.md"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    return app
