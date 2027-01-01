"""Do que saiu na fonte oficial para o que o escritório tem de fazer.

A ligação entre notícia e cliente é por palavra e regime, sem IA: a tela mostra o motivo e o contador
confirma. O texto da Receita nunca é alterado; tudo aqui é comentário do app, à parte.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import psycopg
from banco import abrir_sessao, tarefas
from banco.diagnostico import ClienteDaCarteira, clientes
from banco.noticias import NoticiaGuardada, listar_noticias
from banco.tarefas import NovaTarefa

from api.noticias import atualizar_noticias

JANELA = timedelta(days=15)
PRAZO = timedelta(days=7)
MAX_NOMES = 30

TODOS = frozenset({"simples", "presumido", "real", None})
REGULAR = frozenset({"presumido", "real"})


@dataclass(frozen=True)
class Tema:
    nome: str
    padrao: re.Pattern[str]
    regimes: frozenset[str | None]
    motivo: str
    providencia: str


def _p(texto: str) -> re.Pattern[str]:
    return re.compile(texto, re.IGNORECASE)


TEMAS = (
    Tema("Simples Nacional", _p(r"\bsimples nacional\b|\bMEI\b|microempres|pequeno porte"),
         frozenset({"simples"}), "É do Simples Nacional",
         "Conferir se a mudança afeta a escolha entre ficar no DAS e recolher por fora"),
    Tema("Alíquota", _p(r"al[íi]quota"), TODOS, "A estimativa do cliente usa a alíquota da tabela",
         "Conferir a tabela fiscal e refazer as análises"),
    Tema("Notas fiscais",
         _p(r"notas? fisca|documentos? fisca|\bnf(s|c)?-?e\b|nota t[ée]cnica|leiaute"),
         TODOS, "Emite ou recebe notas fiscais", "Conferir o emissor e o cadastro de produtos e serviços"),
    Tema("Pagamento dividido", _p(r"split payment|pagamento dividido"), REGULAR,
         "Recolhe CBS e IBS pelo regime regular", "Rever o caixa: o imposto sai no momento do recebimento"),
    Tema("Créditos", _p(r"\bcr[ée]ditos?\b|creditamento"), REGULAR, "Aproveita crédito das compras",
         "Conferir se as compras do cliente dão o crédito tratado na publicação"),
    Tema("Apuração e obrigações", _p(r"\bapura[çc][ãa]o\b|\bdeclara[çc]|obriga[çc][õo]es? acess[óo]ria"),
         REGULAR, "Recolhe CBS e IBS pelo regime regular", "Conferir prazos e obrigações do cliente"),
)  # fmt: skip


def temas_da_noticia(n: NoticiaGuardada) -> list[Tema]:
    texto = f"{n.titulo} {n.resumo}"
    return [t for t in TEMAS if t.padrao.search(texto)]


@dataclass(frozen=True)
class Afetado:
    cliente: ClienteDaCarteira
    motivos: list[str]


def afetados(n: NoticiaGuardada, carteira: list[ClienteDaCarteira]) -> list[Afetado]:
    temas = temas_da_noticia(n)
    saida = []
    for c in carteira:
        motivos = [t.motivo for t in temas if c.regime in t.regimes]
        if motivos:
            saida.append(Afetado(c, motivos))
    return saida


def tarefa_da_noticia(n: NoticiaGuardada, quem: list[Afetado], hoje: date) -> NovaTarefa:
    nomes = ", ".join(a.cliente.nome for a in quem[:MAX_NOMES])
    if len(quem) > MAX_NOMES:
        nomes += f" e mais {len(quem) - MAX_NOMES}"
    providencias = "\n".join(f"- {t.providencia}" for t in temas_da_noticia(n))
    return NovaTarefa(
        f"Avaliar: {n.titulo}"[:300], "legislacao",
        detalhe=f"Fonte: {n.link}\n\nO que conferir:\n{providencias}\n\nClientes: {nomes}"[:4000],
        prazo=hoje + PRAZO, chave=f"noticia:{n.id}",
    )  # fmt: skip


def monitorar(con: psycopg.Connection, escritorio_id: UUID, hoje: date) -> tuple[int, int, int]:
    """Abre as tarefas do que saiu e do que falta. Devolve (da legislação, pendências, resolvidas).

    Repetir não duplica: cada notícia vira no máximo uma tarefa por escritório.
    """
    desde = datetime.combine(hoje, datetime.min.time(), UTC) - JANELA
    recentes = [n for n in listar_noticias(con) if n.publicada_em >= desde]
    with abrir_sessao(con, escritorio_id):
        carteira = clientes(con)
        novas = [tarefa_da_noticia(n, quem, hoje) for n in recentes if (quem := afetados(n, carteira))]
        da_lei = tarefas.incluir(con, escritorio_id, novas)
    abertas, resolvidas = tarefas.sincronizar(con, escritorio_id)
    return da_lei, abertas, resolvidas


def ler_fontes(con: psycopg.Connection, buscar: Callable[[str], bytes]) -> None:
    atualizar_noticias(con, buscar)
