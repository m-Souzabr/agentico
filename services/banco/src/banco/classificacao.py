"""Classificação fiscal dos itens das notas: o que está ausente, malformado ou incoerente.

Confere só a estrutura, que não depende de alíquota nem de interpretação: o cClassTrib tem seis
dígitos e começa pelo CST do IBS e da CBS (NT 2025.002). Dizer se o código é o certo para o
produto continua sendo do contador.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg

FONTE = "Nota Técnica 2025.002-RTC (grupo IBSCBS) e tabela de cClassTrib"

SEM_NCM = "NCM ausente ou fora do formato de 8 dígitos"
SEM_CLASSIFICACAO = "Sem CST ou cClassTrib de IBS e CBS"
FORMATO = "CST ou cClassTrib fora do formato"
INCOERENTE = "O cClassTrib não pertence ao CST informado"
NCM_VARIA = "O mesmo produto aparece com NCM diferentes"

# Serviço em NF-e usa NCM "00".
_PROBLEMAS = f"""
  SELECT n.cliente_id, n.id AS nota_id, n.numero AS nota, n.emissao, i.numero AS item, i.codigo,
    i.descricao, i.ncm, i.cst_ibs_cbs, i.c_class_trib, i.valor,
    n.emitente IS NOT DISTINCT FROM c.cnpj AS propria, n.emitente,
    array_remove(ARRAY[
      CASE WHEN i.ncm IS NULL OR (i.ncm !~ '^[0-9]{{8}}$' AND i.ncm <> '00')
        OR i.ncm = '00000000' THEN '{SEM_NCM}' END,
      CASE WHEN i.cst_ibs_cbs IS NULL OR i.c_class_trib IS NULL THEN '{SEM_CLASSIFICACAO}'
        WHEN i.cst_ibs_cbs !~ '^[0-9]{{3}}$' OR i.c_class_trib !~ '^[0-9]{{6}}$' THEN '{FORMATO}'
        WHEN left(i.c_class_trib, 3) <> i.cst_ibs_cbs THEN '{INCOERENTE}' END,
      CASE WHEN min(i.ncm) OVER p <> max(i.ncm) OVER p THEN '{NCM_VARIA}' END
    ], NULL) AS problemas
  FROM nota_item i JOIN nota_fiscal n ON n.id = i.nota_id JOIN cliente c ON c.id = n.cliente_id
  WHERE n.situacao = 'autorizada' AND c.arquivado_em IS NULL
  WINDOW p AS (PARTITION BY n.cliente_id, n.emitente, i.codigo)
"""


@dataclass(frozen=True)
class Revisao:
    notas: int
    itens: int
    com_problema: int
    erros: list[dict[str, Any]]


def revisar(con: psycopg.Connection, limite: int = 200) -> Revisao:
    """Os itens com problema do cliente da sessão, do maior valor para o menor."""
    total = con.execute(
        "SELECT count(DISTINCT n.id), count(i.numero) FROM nota_fiscal n"
        " LEFT JOIN nota_item i ON i.nota_id = n.id WHERE n.situacao = 'autorizada'"
    ).fetchone()
    assert total is not None
    linhas = con.execute(
        "SELECT nota_id, nota, emissao, item, codigo, descricao, ncm, cst_ibs_cbs, c_class_trib,"  # noqa: S608
        f" valor, propria, emitente, problemas, count(*) OVER () FROM ({_PROBLEMAS}) x"
        " WHERE cardinality(problemas) > 0 ORDER BY valor DESC, nota, item LIMIT %s",
        (limite,),
    ).fetchall()
    erros = [
        {
            "id": f"{r[0]}:{r[3]}", "nota": r[1], "emissao": r[2].isoformat(), "item": r[3],
            "codigo": r[4], "descricao": r[5], "ncm": r[6], "cst": r[7], "c_class_trib": r[8],
            "valor": str(r[9]), "propria": r[10], "emitente": r[11], "problemas": r[12],
        }
        for r in linhas
    ]  # fmt: skip
    return Revisao(total[0], total[1], linhas[0][13] if linhas else 0, erros)


def itens_com_problema(con: psycopg.Connection) -> dict[UUID, int]:
    """Quantos itens com problema cada cliente tem, para a análise da carteira."""
    return dict(
        con.execute(
            f"SELECT cliente_id, count(*) FROM ({_PROBLEMAS}) x"  # noqa: S608
            " WHERE cardinality(problemas) > 0 GROUP BY cliente_id"
        ).fetchall()
    )
