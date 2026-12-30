"""Importação de arquivos fiscais de um cliente: lê, confere, guarda o original e grava as notas."""

from dataclasses import asdict
from datetime import date
from typing import Any
from uuid import UUID

import psycopg
from banco import cnpj as cnpj_mod
from banco.armazenamento import Armazenamento
from banco.autenticacao import Usuario
from banco.documentos import DocumentoInvalido, enviar_documento
from banco.notas import (
    ItemParaGravar,
    NotaDeOutroCliente,
    NotaDuplicada,
    NotaInvalida,
    NotaParaGravar,
    chaves_existentes,
    cnpj_do_cliente,
    conferir_cliente,
    gravar_nota,
)
from leitores import NotaFiscal, ler_arquivos

MAX_DIVERGENCIAS = 50


def _para_gravar(n: NotaFiscal) -> NotaParaGravar:
    dados = asdict(n)
    dados["itens"] = [ItemParaGravar(**i) for i in dados["itens"]]
    return NotaParaGravar(**dados)


def importar(
    con: psycopg.Connection,
    armazenamento: Armazenamento,
    usuario: Usuario,
    cliente_id: UUID,
    arquivos: list[tuple[str, bytes]],
) -> dict[str, Any]:
    lote = ler_arquivos(arquivos)
    cnpj_cliente = cnpj_do_cliente(con, usuario, cliente_id)
    existentes = chaves_existentes(con, usuario, cliente_id, [n.chave for _, n in lote.notas])
    importadas: list[dict[str, Any]] = []
    duplicadas: list[dict[str, Any]] = [
        {"arquivo": d.arquivo, "referencia": d.referencia, "igual_a": d.igual_a,
         "conteudo_identico": d.conteudo_identico, "ja_importada": False}
        for d in lote.duplicadas
    ]  # fmt: skip
    invalidas: list[dict[str, str]] = [{"arquivo": p.arquivo, "motivo": p.motivo} for p in lote.problemas]
    sped: list[dict[str, Any]] = []

    for nome, nota in lote.notas:
        if nota.chave in existentes:
            duplicadas.append({"arquivo": nome, "referencia": nota.chave, "igual_a": "importação anterior",
                               "conteudo_identico": False, "ja_importada": True})  # fmt: skip
            continue
        try:
            para_gravar = _para_gravar(nota)
            conferir_cliente(cnpj_cliente, para_gravar)
            if nota.emissao is None:
                raise NotaInvalida("A nota não tem data de emissão")
            doc = enviar_documento(
                con, armazenamento, usuario, cliente_id=cliente_id, nome=nome, tipo="xml",
                competencia=date(nota.emissao.year, nota.emissao.month, 1),
                conteudo=lote.originais[nome],
            )  # fmt: skip
            gravar_nota(con, usuario, cliente_id=cliente_id, documento_id=doc.id, nota=para_gravar)
            con.commit()
        except NotaDuplicada:
            con.rollback()
            duplicadas.append({"arquivo": nome, "referencia": nota.chave, "igual_a": "importação anterior",
                               "conteudo_identico": False, "ja_importada": True})  # fmt: skip
        except (NotaInvalida, NotaDeOutroCliente, DocumentoInvalido) as erro:
            con.rollback()
            invalidas.append({"arquivo": nome, "motivo": str(erro)})
        else:
            importadas.append({
                "arquivo": nome, "chave": nota.chave, "numero": nota.numero, "itens": len(nota.itens),
                "divergencias": nota.divergencias, "situacao": nota.situacao,
            })  # fmt: skip

    for nome, esc in lote.escrituracoes:
        try:
            if not cnpj_cliente or cnpj_mod.normalizar(cnpj_cliente) != esc.cnpj:
                raise NotaDeOutroCliente("Este SPED é de outro CNPJ, não do cliente")
            enviar_documento(
                con, armazenamento, usuario, cliente_id=cliente_id, nome=nome, tipo="sped",
                competencia=date(esc.inicio.year, esc.inicio.month, 1),
                conteudo=lote.originais[nome],
            )  # fmt: skip
            con.commit()
        except (NotaDeOutroCliente, DocumentoInvalido) as erro:
            con.rollback()
            invalidas.append({"arquivo": nome, "motivo": str(erro)})
            continue
        sped.append({
            "arquivo": nome, "periodo": f"{esc.inicio:%m/%Y}", "documentos": len(esc.documentos),
            "itens": sum(len(d.itens) for d in esc.documentos),
            "divergencias": esc.divergencias[:MAX_DIVERGENCIAS], "avisos": esc.avisos[:MAX_DIVERGENCIAS],
        })  # fmt: skip
    return {
        "notas_importadas": importadas,
        "duplicadas": duplicadas,
        "invalidas": invalidas,
        "sped": sped,
    }
