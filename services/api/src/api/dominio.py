"""Relatórios do Domínio (balancete, razão e plano de contas): lê, confere e guarda o original.

O app não entra no Domínio nem guarda a senha: a pessoa salva o relatório lá e envia o arquivo aqui.
Só entra na pasta do cliente o arquivo que passa em todas as conferências.
"""

from datetime import date
from typing import Any
from uuid import UUID

import psycopg
from banco import cnpj as cnpj_mod
from banco.armazenamento import Armazenamento
from banco.autenticacao import Usuario
from banco.documentos import DocumentoInvalido, enviar_documento, envios_por_tipo
from banco.notas import cnpj_do_cliente
from leitores import ArquivoInvalido, RelatorioDominio, ler_relatorio

from api.numeros import atualizar_numeros

RELATORIOS: dict[str, str] = {
    "balancete": "Balancete",
    "razao": "Razão",
    "plano": "Plano de contas",
}


def _brl(valor: Any) -> str:
    texto = f"{valor:,.2f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def _conferencias(r: RelatorioDominio, cnpj_cliente: str | None, competencia: date) -> list[dict[str, Any]]:
    """Cada conferência: id, se passou e a frase que explica."""
    saida: list[dict[str, Any]] = []

    def _add(id_: str, ok: bool, texto: str) -> None:
        saida.append({"id": id_, "ok": ok, "texto": texto})

    if not cnpj_cliente:
        _add("empresa", False, "O cliente não tem CNPJ cadastrado, então não dá para conferir a empresa")
    elif r.cnpj is None:
        _add("empresa", False, "O relatório não traz o CNPJ da empresa")
    elif r.cnpj != cnpj_mod.normalizar(cnpj_cliente):
        nome = f" ({r.empresa})" if r.empresa else ""
        _add("empresa", False, f"O relatório é de outra empresa: CNPJ {cnpj_mod.formatar(r.cnpj)}{nome}")
    else:
        _add("empresa", True, "A empresa do relatório é a do cliente")
    if r.tipo != "plano":
        if r.competencia is None:
            _add("periodo", False, "O relatório não informa o período")
        elif r.competencia != competencia or (r.fim and r.fim.replace(day=1) != competencia):
            _add("periodo", False, f"O período do relatório não é {competencia:%m/%Y}")
        else:
            _add("periodo", True, f"O período é {competencia:%m/%Y}")
        if r.fechado:
            _add("partidas", True, f"Débito e crédito batem: R$ {_brl(r.total_debito)}")
        else:
            _add(
                "partidas", False,
                f"Débito (R$ {_brl(r.total_debito)}) é diferente de crédito (R$ {_brl(r.total_credito)})",
            )  # fmt: skip
    _add(
        "linhas",
        not r.erros,
        "Todas as linhas foram lidas" if not r.erros else f"{len(r.erros)} linha(s) com problema",
    )
    return saida


def receber(
    con: psycopg.Connection,
    armazenamento: Armazenamento,
    usuario: Usuario,
    cliente_id: UUID,
    *,
    tipo: str,
    competencia: date,
    nome: str,
    conteudo: bytes,
) -> dict[str, Any]:
    """Lê e confere o relatório. Guarda o original só se tudo conferir."""
    base: dict[str, Any] = {"arquivo": nome, "tipo": tipo, "lido": False, "conferencias": [], "erros": []}
    try:
        relatorio = ler_relatorio(nome, conteudo, tipo)
    except ArquivoInvalido as erro:
        return {**base, "motivo": str(erro)}
    conferencias = _conferencias(relatorio, cnpj_do_cliente(con, usuario, cliente_id), competencia)
    erros = [{"linha": e.linha, "motivo": e.motivo} for e in relatorio.erros]
    resultado = {**base, "conferencias": conferencias, "erros": erros, "linhas": relatorio.linhas}
    if not all(c["ok"] for c in conferencias):
        return {
            **resultado,
            "motivo": "O arquivo não foi guardado. Corrija o relatório no Domínio e envie de novo",
        }
    try:
        doc = enviar_documento(
            con, armazenamento, usuario, cliente_id=cliente_id, competencia=competencia,
            nome=nome, tipo=tipo, conteudo=conteudo,
        )  # fmt: skip
        con.commit()
    except DocumentoInvalido as erro:
        con.rollback()
        return {**resultado, "motivo": str(erro)}
    aviso = atualizar_numeros(con, usuario, cliente_id, doc.id, nome, conteudo, tipo)
    return {**resultado, "lido": True, "aviso": aviso}


def situacao(
    con: psycopg.Connection, usuario: Usuario, cliente_id: UUID, competencia: date
) -> dict[str, Any]:
    """Lido ou faltando para cada relatório do mês, e a data da última importação do cliente."""
    envios = envios_por_tipo(con, usuario, cliente_id, tuple(RELATORIOS))
    relatorios = []
    for tipo, titulo in RELATORIOS.items():
        achado = next(((d, em) for d, em in envios if d.tipo == tipo and d.competencia == competencia), None)
        relatorios.append({
            "tipo": tipo, "titulo": titulo, "lido": achado is not None,
            "arquivo": achado[0].nome if achado else None,
            "importado_em": achado[1].isoformat() if achado else None,
        })  # fmt: skip
    return {
        "competencia": competencia.isoformat(),
        "relatorios": relatorios,
        "ultima_importacao": envios[0][1].isoformat() if envios else None,
    }
