"""O trabalho das etapas do agente e o que cada aprovação produz.

Simulação: calcula e, aprovada, vira o relatório do cliente. Revisão das notas: aponta a classificação
a corrigir e, aprovada, vira parecer e tarefa. Plano de ação: monta tarefas e comunicado e, aprovado,
abre as tarefas e registra a orientação.
"""

import hashlib
from datetime import date
from typing import Any
from uuid import UUID

import psycopg
from banco import classificacao, tarefas
from banco import workflows as wf
from banco.artefatos import publicar_do_andamento
from banco.autenticacao import Usuario
from banco.regras import RegraNaoEncontrada, regras_das_versoes
from banco.tarefas import CHECKLIST, NovaTarefa

from api.analise import analisar_cliente
from api.configuracao import configuracao
from api.relatorio import conclusao, recomendacoes, relatorio

MANTER = "manter"  # decisão do contador sobre um item: não corrigir, ou tirar do plano


def _mes(texto: str) -> date:
    return date.fromisoformat(f"{texto}-01")


def _daqui_a_seis_meses(d: date) -> date:
    mes = d.month + 6
    return date(d.year + (mes - 1) // 12, (mes - 1) % 12 + 1, 1)


def _cliente(a: wf.Andamento) -> UUID:
    assert a.cliente_id is not None  # todo workflow do catálogo é por cliente
    return a.cliente_id


def _arquivos(ctx: wf.ContextoEtapa, tipos: tuple[str, ...]) -> list[dict[str, Any]]:
    linhas = ctx.con.execute(
        "SELECT id, nome, tipo, competencia, hash_sha256 FROM documento WHERE tipo = ANY(%s)"
        " ORDER BY competencia DESC, nome LIMIT 60",
        (list(tipos),),
    ).fetchall()
    return [
        {"id": str(i), "nome": n, "tipo": t, "competencia": c.isoformat(), "hash": h}
        for i, n, t, c, h in linhas
    ]


# Simulação --------------------------------------------------------------------------------------------


def simular(ctx: wf.ContextoEtapa) -> wf.Resultado:
    reunido = wf.dados_da_etapa(ctx.con, ctx.andamento.id, 1)
    analise = analisar_cliente(
        ctx.con, ctx.andamento.escritorio_id, _cliente(ctx.andamento), configuracao().hoje(),
        periodo=_mes(reunido["periodo"]), regime=reunido["regime"],
    )  # fmt: skip
    if analise["situacao"] == "sem_estimativa":
        return wf.Resultado("aguardando_dados", dados={"analise": analise}, pendencias=[analise["motivo"]])
    return wf.Resultado(
        dados={"analise": analise, "relatorio_md": relatorio(analise)},
        arquivos=_arquivos(ctx, ("balancete", "pgdas", "faturamento")),
        regras=analise["regras"],
    )


def _publicar_simulacao(
    con: psycopg.Connection, u: Usuario, a: wf.Andamento, etapas: list[wf.EtapaAndamento]
) -> None:
    feito = etapas[1]
    analise = feito.resultado["analise"]
    inicio = date.fromisoformat(analise["periodo"])
    try:
        regras = regras_das_versoes(con, u.escritorio_id, [r["versao"] for r in analise["regras"]])
    except RegraNaoEncontrada as e:
        raise wf.EstadoIncompativel(str(e)) from None
    fontes = [f["nome"] for f in feito.arquivos] + sorted({r["norma"] for r in analise["regras"]})
    publicar_do_andamento(
        con, u, andamento_id=a.id, cliente_id=_cliente(a), titulo="Impacto da reforma tributária",
        conteudo_md=feito.resultado["relatorio_md"], competencia=inicio, fontes=fontes, regras=regras,
        validade=_daqui_a_seis_meses(inicio),
    )  # fmt: skip


# Revisão das notas ------------------------------------------------------------------------------------


def revisar_notas(ctx: wf.ContextoEtapa) -> wf.Resultado:
    r = classificacao.revisar(ctx.con)
    return wf.Resultado(
        dados={"notas": r.notas, "itens": r.itens, "com_problema": r.com_problema, "erros": r.erros,
               "fonte": classificacao.FONTE},
        arquivos=_arquivos(ctx, ("xml",)),
    )  # fmt: skip


def _publicar_revisao(
    con: psycopg.Connection, u: Usuario, a: wf.Andamento, etapas: list[wf.EtapaAndamento]
) -> None:
    r = etapas[1].resultado
    corrigir = [e for e in r["erros"] if a.premissas.get(f"item:{e['id']}") != MANTER]
    hoje = configuracao().hoje()
    fora = r["com_problema"] - len(r["erros"])

    def linha(e: dict[str, Any]) -> str:
        quem = "" if e["propria"] else ", nota de fornecedor"
        nome = f"{e['codigo']} {e['descricao']}".replace("\n", " ")
        return f"- Nota {e['nota']}, item {e['item']} ({nome}{quem}): {'; '.join(e['problemas'])}"

    correcoes = "\n".join(map(linha, corrigir)) or "- Nenhuma correção"
    md = f"""# Revisão da classificação das notas

## Conclusão

{len(corrigir)} de {r["itens"]} itens precisam de correção no CST, no cClassTrib ou no NCM.

## Resultado

- Notas revisadas: {r["notas"]}
- Itens revisados: {r["itens"]}
- Itens a corrigir: {len(corrigir)}
- Itens mantidos por decisão do contador: {len(r["erros"]) - len(corrigir)}

## Correções

{correcoes}

## Premissas

- Confere a estrutura dos códigos, não se o código é o certo para cada produto
{f"- Há mais {fora} itens com problema fora desta lista, de menor valor" if fora else ""}

## Quando rever

- Importação de notas novas
- Mudança na tabela de cClassTrib
"""
    publicar_do_andamento(
        con, u, andamento_id=a.id, cliente_id=_cliente(a), titulo="Revisão da classificação das notas",
        conteudo_md=md, competencia=hoje.replace(day=1),
        fontes=[r["fonte"], f"{r['notas']} notas importadas"], regras=[], validade=None,
    )  # fmt: skip
    if corrigir:
        proprias = sum(e["propria"] for e in corrigir)
        tarefas.criar(con, u, [NovaTarefa(
            f"Corrigir a classificação de {len(corrigir)} itens das notas", "adequacao", _cliente(a),
            f"Notas emitidas pelo cliente: {proprias}. De fornecedores: {len(corrigir) - proprias}."
            " A lista está no parecer da revisão.",
            chave=f"revisao:{a.id}:{a.versao_premissas}",
        )])  # fmt: skip


# Plano de ação ----------------------------------------------------------------------------------------


def _comunicado(nome: str, analise: dict[str, Any], acoes: list[str]) -> str:
    texto = f"Olá, equipe da {nome}.\n\nAnalisamos o efeito da reforma tributária na sua empresa."
    if analise["situacao"] != "sem_estimativa":
        texto += f" {conclusao(analise)} É uma estimativa, com base nos seus números atuais."
    passos = "\n".join(f"{n}. {x}" for n, x in enumerate(acoes, 1))
    return f"{texto}\n\nO que vamos fazer juntos:\n{passos}\n\nQualquer dúvida, fale com o escritório."


def montar_plano(ctx: wf.ContextoEtapa) -> wf.Resultado:
    a = ctx.andamento
    analise = analisar_cliente(ctx.con, a.escritorio_id, _cliente(a), configuracao().hoje())
    acoes = recomendacoes(analise)
    prazo = analise["prazo"]
    plano = [{"titulo": x, "tipo": "adequacao", "prazo": prazo if n == 0 else None}
             for n, x in enumerate(acoes)]  # fmt: skip
    if analise["regime"]:
        plano += [{"titulo": x, "tipo": "adequacao", "prazo": None} for x in CHECKLIST[analise["regime"]]]
    for t in plano:
        t["id"] = hashlib.sha256(str(t["titulo"]).encode()).hexdigest()[:12]
    linhas = ctx.con.execute(
        "SELECT titulo, versao FROM artefato WHERE estado = 'aprovado' ORDER BY aprovado_em DESC"
    ).fetchall()
    nome = a.cliente_nome or "empresa"
    do_cliente = acoes or [str(t["titulo"]) for t in plano[:3]]
    return wf.Resultado(
        dados={"tarefas": plano, "comunicado": _comunicado(nome, analise, do_cliente)},
        arquivos=[{"nome": f"Parecer: {t} (versão {v})"} for t, v in linhas],
        regras=analise["regras"],
    )


def _abrir_plano(
    con: psycopg.Connection, u: Usuario, a: wf.Andamento, etapas: list[wf.EtapaAndamento]
) -> None:
    r, cliente_id = etapas[1].resultado, _cliente(a)
    comunicado = a.premissas.get("comunicado") or r["comunicado"]
    # Título repetido do checklist do cliente não abre duas vezes.
    do_checklist = {x for itens in CHECKLIST.values() for x in itens}
    novas = [
        NovaTarefa(
            t["titulo"], t["tipo"], cliente_id, prazo=date.fromisoformat(t["prazo"]) if t["prazo"] else None,
            chave=f"checklist:{cliente_id}:{t['titulo']}" if t["titulo"] in do_checklist
            else f"plano:{a.id}:{t['id']}",
        )
        for t in r["tarefas"]
        if a.premissas.get(f"tarefa:{t['id']}") != MANTER
    ]  # fmt: skip
    novas.append(
        NovaTarefa(
            "Enviar o comunicado da reforma ao cliente", "outra", cliente_id, comunicado[:4000],
            date.fromisoformat(etapas[0].resultado["prazo_comunicado"]), f"plano:{a.id}:comunicado",
        )
    )  # fmt: skip
    tarefas.criar(con, u, novas)
    tarefas.registrar_orientacao(con, u, cliente_id, comunicado, "plano")


wf.registrar_etapa("simulacao", 2, simular)
wf.registrar_etapa("revisao_notas", 2, revisar_notas)
wf.registrar_etapa("plano_acao", 2, montar_plano)
wf.ao_aprovar("simulacao", _publicar_simulacao)
wf.ao_aprovar("revisao_notas", _publicar_revisao)
wf.ao_aprovar("plano_acao", _abrir_plano)
