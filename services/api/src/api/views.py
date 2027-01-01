"""API HTTP sobre os módulos do banco. A sessão é a do cookie; toda mudança exige o token de CSRF."""

import asyncio
import json
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, date
from typing import Any
from uuid import UUID

import psycopg
from banco.artefatos import ArtefatoInvalido, exportar_md, listar_pareceres, obter_parecer
from banco.autenticacao import CredenciaisInvalidas, Papel, Usuario, entrar, sair
from banco.clientes import (
    Cliente,
    ClienteInvalido,
    criar_cliente,
    listar_clientes,
    mudar_perfil,
    obter_cliente,
)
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
from banco.noticias import estado_da_leitura, listar_noticias
from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse, StreamingHttpResponse
from django.middleware.csrf import get_token, rotate_token
from django.utils.text import slugify
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from api.acesso import CHAVE_DO_TOKEN, conexao, usuario_da_sessao
from api.configuracao import configuracao
from api.dominio import RELATORIOS, receber, situacao
from api.importacao import importar
from api.monitoramento import temas_da_noticia
from api.noticias import atualizar_noticias
from api.numeros import atualizar_numeros
from api.parecer_html import parecer_html
from api.planilha_de_regras import PlanilhaInvalida, importar_regras, ler_planilha
from api.rest import Erro, exigir_csrf

MAX_ARQUIVOS_IMPORTACAO = 200
MAX_BYTES_IMPORTACAO = 300 * 1024 * 1024
MAX_BYTES_REGRAS = 1024 * 1024
TIPOS_DE_DOCUMENTO = ("balancete", "pgdas", "faturamento", "xml", "sped", "razao", "plano", "outro")


class Credenciais(serializers.Serializer[Any]):
    email = serializers.CharField(max_length=200)
    senha = serializers.CharField(max_length=200, trim_whitespace=False)


class NovoCliente(serializers.Serializer[Any]):
    nome = serializers.CharField(max_length=200, allow_blank=True)
    cnpj = serializers.CharField(max_length=40, allow_blank=True)
    regime = serializers.CharField(allow_null=True, required=False, default=None)


class Perfil(serializers.Serializer[Any]):
    regime = serializers.CharField(allow_null=True)
    compradores = serializers.CharField(allow_null=True)


def _validos(modelo: type[serializers.Serializer[Any]], request: Request) -> dict[str, Any]:
    dados = modelo(data=request.data)
    if not dados.is_valid():
        campo, erros = next(iter(dados.errors.items()))
        raise Erro(422, f"{campo}: {erros[0]}")
    return dict(dados.validated_data)


def _eu(request: Request) -> Usuario:
    usuario: Usuario = request.user.dados  # type: ignore[union-attr]
    return usuario


def _usuario(u: Usuario) -> dict[str, str]:
    return {"id": str(u.id), "nome": u.nome, "email": u.email, "papel": u.papel.value}


def _data(valor: Any) -> str | None:
    return valor.isoformat() if valor else None


def _cliente(c: Cliente) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "nome": c.nome,
        "cnpj": c.cnpj,
        "regime": c.regime,
        "compradores": c.compradores,
        "n_documentos": c.n_documentos,
        "ultima_competencia": _data(c.ultima_competencia),
        "tem_balancete": c.tem_balancete,
        "tem_xml": c.tem_xml,
        "dados_faltando": c.dados_faltando,
        "sem_estimativa": c.sem_estimativa,
        "proximo_passo": c.proximo_passo,
    }


def _obter(con: psycopg.Connection, u: Usuario, cliente_id: UUID) -> Cliente:
    encontrado = obter_cliente(con, u, cliente_id)
    if encontrado is None:
        raise Erro(404, "Cliente não encontrado")
    return encontrado


def _baixar(conteudo: bytes | str, tipo: str, nome: str) -> HttpResponse:
    return HttpResponse(
        conteudo,
        content_type=tipo,
        headers={
            "Content-Disposition": f'attachment; filename="{nome}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


# Sessão


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def saude(request: Request) -> Response:
    """Para o servidor de hospedagem saber que o app e o banco respondem."""
    conexao(request._request).execute("SELECT 1")
    return Response({"ok": True})


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def sessao(request: Request) -> Response:
    """Primeira chamada da interface: diz quem entrou e entrega o cookie de CSRF."""
    get_token(request._request)
    u = usuario_da_sessao(request._request)
    return Response({"usuario": _usuario(u) if u else None})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def login(request: Request) -> Response:
    exigir_csrf(request)
    dados = _validos(Credenciais, request)
    config = configuracao()
    chave = dados["email"].strip().lower()
    agora = config.relogio()
    recentes = [t for t in config.falhas_login[chave] if agora - t < config.janela_login_s]
    config.falhas_login[chave] = recentes
    if len(recentes) >= config.max_falhas_login:
        raise Erro(429, "Muitas tentativas. Aguarde alguns minutos")
    con = conexao(request._request)
    try:
        aberta = entrar(con, dados["email"], dados["senha"])
    except CredenciaisInvalidas:
        config.falhas_login[chave].append(agora)
        raise Erro(401, "E-mail ou senha incorretos") from None
    con.commit()
    config.falhas_login.pop(chave, None)
    request._request.session.flush()
    request._request.session[CHAVE_DO_TOKEN] = aberta.token
    rotate_token(request._request)
    return Response({"usuario": _usuario(aberta.usuario)})


@api_view(["POST"])
def logout(request: Request) -> Response:
    con = conexao(request._request)
    sair(con, request._request.session[CHAVE_DO_TOKEN])
    con.commit()
    request._request.session.flush()
    return Response(status=204)


@api_view(["GET"])
def eu(request: Request) -> Response:
    return Response(_usuario(_eu(request)))


# Clientes e arquivos


@api_view(["GET", "POST"])
def clientes(request: Request) -> Response:
    con, u = conexao(request._request), _eu(request)
    if request.method == "GET":
        return Response([_cliente(c) for c in listar_clientes(con, u, request.query_params.get("busca"))])
    dados = _validos(NovoCliente, request)
    try:
        cid = criar_cliente(con, u, nome=dados["nome"], cnpj=dados["cnpj"], regime=dados["regime"])
    except ClienteInvalido as erro:
        raise Erro(422, str(erro)) from None
    con.commit()
    return Response(_cliente(_obter(con, u, cid)), status=201)


@api_view(["GET"])
def cliente(request: Request, cliente_id: UUID) -> Response:
    return Response(_cliente(_obter(conexao(request._request), _eu(request), cliente_id)))


@api_view(["POST"])
def perfil(request: Request, cliente_id: UUID) -> Response:
    """Regime e quem compra do cliente: os dois mudam a análise."""
    con, u = conexao(request._request), _eu(request)
    _obter(con, u, cliente_id)
    dados = _validos(Perfil, request)
    try:
        mudar_perfil(con, u, cliente_id, regime=dados["regime"], compradores=dados["compradores"])
    except ClienteInvalido as erro:
        raise Erro(422, str(erro)) from None
    con.commit()
    return Response(_cliente(_obter(con, u, cliente_id)))


@api_view(["GET", "POST"])
def documentos(request: Request, cliente_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    _obter(con, u, cliente_id)
    if request.method == "POST":
        return _enviar(request, con, u, cliente_id)
    grupos: dict[date, list[dict[str, Any]]] = {}
    for d in listar_documentos(con, u, cliente_id):
        grupos.setdefault(d.competencia, []).append(
            {"id": str(d.id), "nome": d.nome, "tipo": d.tipo, "tamanho_bytes": d.tamanho_bytes}
        )
    return Response(
        [
            {"competencia": c.isoformat(), "documentos": docs}
            for c, docs in sorted(grupos.items(), reverse=True)
        ]
    )


def _enviar(request: Request, con: psycopg.Connection, u: Usuario, cliente_id: UUID) -> Response:
    arquivo = request.FILES.get("arquivo")
    if arquivo is None:
        raise Erro(422, "Escolha um arquivo")
    tipo = request._request.POST.get("tipo", "")
    if tipo not in TIPOS_DE_DOCUMENTO:
        raise Erro(422, "Tipo de arquivo inválido")
    try:
        mes = date.fromisoformat(f"{request._request.POST.get('competencia', '')}-01")
    except ValueError:
        raise Erro(422, "Competência inválida: use AAAA-MM") from None
    try:
        doc = enviar_documento(
            con, configuracao().armazenamento, u, cliente_id=cliente_id, competencia=mes,
            nome=arquivo.name or "", tipo=tipo, conteudo=arquivo.read(TAMANHO_MAXIMO + 1),
        )  # fmt: skip
    except DocumentoInvalido as erro:
        con.rollback()
        raise Erro(422, str(erro)) from None
    con.commit()
    aviso = None
    if tipo in ("balancete", "pgdas", "faturamento"):
        arquivo.seek(0)
        aviso = atualizar_numeros(con, u, cliente_id, doc.id, doc.nome, arquivo.read(), tipo)
    return Response(
        {"id": str(doc.id), "nome": doc.nome, "hash_sha256": doc.hash_sha256, "aviso": aviso}, status=201
    )


@api_view(["GET"])
def baixar(request: Request, cliente_id: UUID, documento_id: UUID) -> HttpResponse:
    try:
        conteudo = ler_documento(
            conexao(request._request), configuracao().armazenamento, _eu(request), documento_id, cliente_id
        )
    except DocumentoNaoEncontrado:
        raise Erro(404, "Arquivo não encontrado") from None
    return _baixar(conteudo, "application/octet-stream", str(documento_id))


@api_view(["POST"])
def importacao(request: Request, cliente_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    _obter(con, u, cliente_id)
    arquivos = request.FILES.getlist("arquivos")
    if not arquivos or len(arquivos) > MAX_ARQUIVOS_IMPORTACAO:
        raise Erro(422, f"Envie de 1 a {MAX_ARQUIVOS_IMPORTACAO} arquivos por vez")
    if sum(a.size or 0 for a in arquivos) > MAX_BYTES_IMPORTACAO:
        raise Erro(413, "Os arquivos passam de 300 MB no total")
    lidos = [(a.name or "sem-nome", a.read(TAMANHO_MAXIMO + 1)) for a in arquivos]
    return Response(importar(con, configuracao().armazenamento, u, cliente_id, lidos))


def _competencia(texto: str | None) -> date:
    try:
        return date.fromisoformat(f"{texto or ''}-01")
    except ValueError:
        raise Erro(422, "Competência inválida: use AAAA-MM") from None


@api_view(["GET", "POST"])
def dominio(request: Request, cliente_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    _obter(con, u, cliente_id)
    if request.method == "GET":
        return Response(situacao(con, u, cliente_id, _competencia(request.query_params.get("competencia"))))
    arquivo = request.FILES.get("arquivo")
    tipo = request._request.POST.get("tipo", "")
    if arquivo is None:
        raise Erro(422, "Escolha um arquivo")
    if tipo not in RELATORIOS:
        raise Erro(422, "Tipo de relatório inválido")
    if (arquivo.size or 0) > TAMANHO_MAXIMO:
        raise Erro(413, "O arquivo passa de 50 MB")
    competencia = _competencia(request._request.POST.get("competencia"))
    return Response(
        receber(
            con,
            configuracao().armazenamento,
            u,
            cliente_id,
            tipo=tipo,
            competencia=competencia,
            nome=arquivo.name or "sem-nome",
            conteudo=arquivo.read(TAMANHO_MAXIMO + 1),
        )  # fmt: skip
    )


@api_view(["GET"])
def notas(request: Request, cliente_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    _obter(con, u, cliente_id)
    return Response(
        [
            {
                "id": str(n.id), "chave": n.chave, "modelo": n.modelo, "numero": n.numero,
                "emissao": n.emissao.isoformat(), "saida": n.saida, "situacao": n.situacao,
                "itens": n.n_itens, "total_nota": str(n.total_nota) if n.total_nota is not None else None,
                "divergencias": n.n_divergencias,
            }
            for n in listar_notas(con, u, cliente_id)
        ]
    )  # fmt: skip


# Normas


@api_view(["GET"])
def normas(request: Request) -> Response:
    return Response(
        [
            {"norma": n.rotulo, "ementa": n.ementa, "fonte_url": n.fonte_url,
             "vigencia_inicio": n.vigencia_inicio.isoformat(), "vigencia_fim": _data(n.vigencia_fim)}
            for n in listar_normas(conexao(request._request))
        ]
    )  # fmt: skip


@api_view(["GET"])
def busca_de_normas(request: Request) -> Response:
    """Só devolve dispositivos vigentes na data (hoje, se não vier), com a fonte oficial."""
    q = request.query_params.get("q")
    if q is None or len(q) > 200:
        raise Erro(422, "Informe o que buscar, com até 200 letras")
    em = request.query_params.get("em")
    try:
        quando = date.fromisoformat(em) if em else configuracao().hoje()
    except ValueError:
        raise Erro(422, "Data inválida: use AAAA-MM-DD") from None
    return Response(
        [
            {"norma": t.norma, "referencia": t.referencia, "trecho": t.trecho, "fonte_url": t.fonte_url,
             "vigencia_inicio": t.vigencia_inicio.isoformat(), "vigencia_fim": _data(t.vigencia_fim)}
            for t in buscar_normas(conexao(request._request), q, quando)
        ]
    )  # fmt: skip


# Regras fiscais


@api_view(["POST"])
def importar_planilha_de_regras(request: Request) -> Response:
    """Cadastra as regras da planilha, todas sem revisão. Só quem entra no painel pode enviar."""
    con, u = conexao(request._request), _eu(request)
    if u.papel is Papel.USUARIO:
        raise Erro(403, "Só o administrador e o contador responsável cadastram regras")
    arquivo = request.FILES.get("arquivo")
    if arquivo is None:
        raise Erro(422, "Escolha a planilha")
    if (arquivo.size or 0) > MAX_BYTES_REGRAS:
        raise Erro(413, "A planilha passa de 1 MB")
    try:
        linhas = ler_planilha(arquivo.read())
    except PlanilhaInvalida as erro:
        raise Erro(422, str(erro)) from None
    resultado = importar_regras(con, u, linhas)
    con.commit()
    return Response(
        {
            grupo: [
                {"tributo": r.tributo, "chave": r.chave, "vigencia_inicio": r.vigencia_inicio.isoformat()}
                for r in getattr(resultado, grupo)
            ]
            for grupo in ("cadastradas", "ja_existiam", "diferentes")
        }
    )


# Pareceres


@api_view(["GET"])
def pareceres(request: Request) -> Response:
    hoje = configuracao().hoje()
    busca = request.query_params.get("busca")
    return Response(
        [
            {
                "id": str(p.id),
                "cliente_id": str(p.cliente_id),
                "cliente_nome": p.cliente_nome,
                "titulo": p.titulo,
                "competencia": _data(p.competencia),
                "validade": _data(p.validade),
                "vencido": bool(p.validade and p.validade < hoje),
                "estado": p.estado,
                "aprovado_em": _data(p.aprovado_em),
                "versao": p.versao,
            }
            for p in listar_pareceres(conexao(request._request), _eu(request), busca)
        ]
    )


def _parecer(request: Request, parecer_id: UUID) -> Any:
    try:
        return obter_parecer(conexao(request._request), _eu(request), parecer_id)
    except ArtefatoInvalido:
        raise Erro(404, "Parecer não encontrado") from None


@api_view(["GET"])
def parecer(request: Request, parecer_id: UUID) -> Response:
    p = _parecer(request, parecer_id)
    a = p.artefato
    return Response(
        {
            "id": str(a.id),
            "titulo": a.titulo,
            "cliente_id": str(a.cliente_id),
            "cliente_nome": p.cliente_nome,
            "competencia": _data(a.competencia),
            "estado": a.estado,
            "versao": a.versao,
            "conteudo_md": a.conteudo_md,
            "fontes": a.fontes,
            "regras": [{"tributo": t, "chave": c, "versao": v} for t, c, v in p.regras],
            "aprovador": p.aprovador_nome,
            "aprovado_em": _data(a.aprovado_em),
            "validade": _data(a.validade),
            "vencido": bool(a.validade and a.validade < configuracao().hoje()),
            "versoes": [{"id": str(i), "versao": v, "estado": e} for i, v, e in p.versoes],
        }
    )


@api_view(["GET"])
def parecer_md(request: Request, parecer_id: UUID) -> HttpResponse:
    p = _parecer(request, parecer_id)
    texto = exportar_md(conexao(request._request), _eu(request), p.artefato)
    return _baixar(texto, "text/markdown; charset=utf-8", f"parecer-{p.artefato.id}.md")


@api_view(["GET"])
def parecer_para_o_cliente(request: Request, parecer_id: UUID) -> HttpResponse:
    """O documento do cliente final. `?graficos=nao` troca os gráficos por tabelas; `?baixar=sim` baixa."""
    p = _parecer(request, parecer_id)
    graficos = request.query_params.get("graficos") != "nao"
    hoje = configuracao().hoje()
    if request.query_params.get("baixar") == "sim":
        nome = slugify(f"parecer {p.cliente_nome} {p.artefato.titulo}")[:100]
        return _baixar(parecer_html(p, hoje, graficos=graficos), "text/html; charset=utf-8", f"{nome}.html")
    nonce = secrets.token_urlsafe(16)
    resposta = HttpResponse(parecer_html(p, hoje, graficos=graficos, nonce=nonce))
    resposta["Content-Security-Policy"] = (
        "default-src 'none'; font-src data:; img-src data:; style-src 'unsafe-inline';"
        f" script-src 'nonce-{nonce}'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    return resposta


@api_view(["GET"])
def noticias(request: Request) -> Response:
    """Notícias da Receita guardadas aqui. A fonte é lida de tempos em tempos; se cair, a lista segue."""
    con = conexao(request._request)
    atualizar_noticias(con, configuracao().buscar_noticias)
    lista = listar_noticias(con)
    leitura = estado_da_leitura(con)
    con.commit()
    return Response(
        {
            "noticias": [
                {
                    "id": str(n.id),
                    "titulo": n.titulo,
                    "link": n.link,
                    "resumo": n.resumo,
                    "publicada_em": n.publicada_em.astimezone(UTC).isoformat(),
                    "assunto": n.assunto,
                    "fonte": n.fonte,
                    # Leitura do app, separada do texto da Receita.
                    "temas": [{"nome": t.nome, "providencia": t.providencia} for t in temas_da_noticia(n)],
                }
                for n in lista
            ],
            "leitura": {
                "ultima_leitura": leitura.ultima_leitura.astimezone(UTC).isoformat()
                if leitura.ultima_leitura
                else None,
                "origem": leitura.origem,
                "com_falha": leitura.falha is not None,
            },
            "licenca": {
                "nome": "Creative Commons Atribuição-SemDerivações 3.0 (CC BY-ND 3.0)",
                "url": "https://creativecommons.org/licenses/by-nd/3.0/deed.pt_BR",
            },
        }
    )


# Resposta aos poucos: o caminho que o chat (#30) vai usar

TEXTO_DE_TESTE = "Esta é uma resposta de teste. Ela chega aos poucos, como vai chegar a do agente no chat."
INTERVALO_DE_TESTE_S = 0.08


@api_view(["GET"])
def resposta_de_teste(request: Request) -> StreamingHttpResponse:
    async def eventos() -> AsyncIterator[str]:
        for palavra in TEXTO_DE_TESTE.split(" "):
            yield f"data: {json.dumps({'texto': palavra + ' '}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(INTERVALO_DE_TESTE_S)
        yield "event: fim\ndata: {}\n\n"

    return StreamingHttpResponse(
        eventos(),
        content_type="text/event-stream; charset=utf-8",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


# Fora da API


@csrf_exempt
def rota_desconhecida(_request: HttpRequest) -> JsonResponse:
    return JsonResponse({"detail": "Endereço não encontrado"}, status=404)


def csrf_recusado(_request: HttpRequest, reason: str = "") -> HttpResponse:
    return HttpResponse(
        "A página ficou aberta por muito tempo. Volte, recarregue e tente de novo.",
        status=403,
        content_type="text/plain; charset=utf-8",
    )


@ensure_csrf_cookie
def interface(_request: HttpRequest) -> HttpResponse:
    pagina = settings.PASTA_DA_INTERFACE / "index.html"
    try:
        conteudo = pagina.read_bytes()
    except FileNotFoundError:
        return HttpResponse(
            "A interface ainda não foi montada. Rode `npm run build` ou use `npm run dev`.",
            status=503,
            content_type="text/plain; charset=utf-8",
        )
    return HttpResponse(conteudo, headers={"Cache-Control": "no-cache"})
