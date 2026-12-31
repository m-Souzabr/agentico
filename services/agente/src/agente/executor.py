"""Laço do agente. O modelo só pede ferramentas; quem decide e executa é o servidor.

- O cliente da sessão é definido pelo servidor ao iniciar a execução e nunca vem do modelo.
- Ferramentas que exigem aprovação pausam a execução até o contador responsável decidir.
- Há um teto de gasto por execução, e todo o histórico fica no banco do app.
"""

import json
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from banco import abrir_sessao
from banco.autenticacao import Acao, Usuario, exigir

from agente.modelo import ChamadaFerramenta, Modelo, Precos
from agente.privacidade import AVISO_PARA_O_MODELO, Mascarador, envelopar_conteudo

EM_ANDAMENTO = "em_andamento"
AGUARDANDO = "aguardando_aprovacao"
CONCLUIDA = "concluida"
POR_CUSTO = "interrompida_por_custo"


class ExecucaoInvalida(Exception):
    pass


@dataclass(frozen=True)
class Contexto:
    """O que uma ferramenta recebe. O cliente é o da execução, fixado pelo servidor.

    Sem cliente, a pergunta é geral, do escritório.
    """

    conexao: psycopg.Connection
    usuario: Usuario
    cliente_id: UUID | None
    execucao_id: UUID

    def sessao(self) -> AbstractContextManager[psycopg.Connection]:
        return abrir_sessao(self.conexao, self.usuario.escritorio_id, self.cliente_id)


@dataclass(frozen=True)
class Ferramenta:
    nome: str
    descricao: str
    parametros: dict[str, Any]  # JSON Schema do objeto de argumentos
    executar: Callable[[Contexto, dict[str, Any]], Any]
    exige_aprovacao: bool = False
    # Só ferramentas que de fato precisam de CPF, nomes ou contas devolvem esses dados sem máscara.
    precisa_dados_pessoais: bool = False
    # O resultado vem de arquivo ou site: entra no envelope de conteúdo não confiável.
    conteudo_externo: bool = False

    def esquema(self) -> dict[str, Any]:
        parametros = {"type": "object", "additionalProperties": False, **self.parametros}
        return {
            "type": "function",
            "name": self.nome,
            "description": self.descricao,
            "parameters": parametros,
            "strict": False,
        }


@dataclass(frozen=True)
class Configuracao:
    modelo: str
    instrucoes: str
    precos: Precos
    teto_custo_usd: Decimal
    max_passos: int = 10
    max_tokens_saida: int = 4096
    mascarador: Mascarador | None = None


@dataclass(frozen=True)
class Resultado:
    execucao_id: UUID
    estado: str
    texto: str | None = None
    pendente: dict[str, Any] | None = None


@dataclass
class _Execucao:
    id: UUID
    escritorio_id: UUID
    cliente_id: UUID | None
    estado: str
    custo: Decimal
    teto: Decimal
    proximo_seq: int = 1
    eventos: list[tuple[str, dict[str, Any]]] = field(default_factory=list)


def _json(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False, default=str)


def _validar(argumentos: dict[str, Any], parametros: dict[str, Any]) -> str | None:
    """Recusa argumento desconhecido (inclusive `cliente_id`) e falta de obrigatório."""
    permitidos = set(parametros.get("properties", {}))
    sobra = set(argumentos) - permitidos
    if sobra:
        return f"Argumentos não permitidos: {sorted(sobra)}"
    falta = set(parametros.get("required", [])) - set(argumentos)
    if falta:
        return f"Argumentos obrigatórios ausentes: {sorted(falta)}"
    return None


def _carregar(conexao: psycopg.Connection, usuario: Usuario, execucao_id: UUID) -> _Execucao:
    with abrir_sessao(conexao, usuario.escritorio_id):
        linha = conexao.execute(
            "SELECT id, escritorio_id, cliente_id, estado, custo_usd, teto_custo_usd"
            " FROM execucao WHERE id = %s",
            (execucao_id,),
        ).fetchone()
        if linha is None:
            raise ExecucaoInvalida(f"Execução {execucao_id} não encontrada")
        eventos = conexao.execute(
            "SELECT seq, tipo, conteudo FROM execucao_evento WHERE execucao_id = %s ORDER BY seq",
            (execucao_id,),
        ).fetchall()
    ex = _Execucao(linha[0], linha[1], linha[2], linha[3], linha[4], linha[5])
    ex.eventos = [(e[1], e[2]) for e in eventos]
    ex.proximo_seq = (eventos[-1][0] + 1) if eventos else 1
    return ex


def _registrar(  # noqa: PLR0913
    conexao: psycopg.Connection,
    ex: _Execucao,
    tipo: str,
    conteudo: dict[str, Any],
    tokens_entrada: int = 0,
    tokens_saida: int = 0,
    custo: Decimal = Decimal(0),
) -> None:
    with abrir_sessao(conexao, ex.escritorio_id, ex.cliente_id):
        conexao.execute(
            "INSERT INTO execucao_evento (escritorio_id, cliente_id, execucao_id, seq, tipo,"
            " conteudo, tokens_entrada, tokens_saida, custo_usd)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                ex.escritorio_id, ex.cliente_id, ex.id, ex.proximo_seq, tipo, _json(conteudo),
                tokens_entrada, tokens_saida, custo,
            ),
        )  # fmt: skip
        if custo:
            conexao.execute(
                "UPDATE execucao SET custo_usd = custo_usd + %s, atualizada_em = now()"
                " WHERE id = %s",
                (custo, ex.id),
            )
    ex.proximo_seq += 1
    ex.eventos.append((tipo, conteudo))
    ex.custo += custo


def _estado(conexao: psycopg.Connection, ex: _Execucao, estado: str) -> None:
    with abrir_sessao(conexao, ex.escritorio_id, ex.cliente_id):
        conexao.execute(
            "UPDATE execucao SET estado = %s, atualizada_em = now() WHERE id = %s", (estado, ex.id)
        )
    ex.estado = estado


def _entrada(ex: _Execucao) -> list[dict[str, Any]]:
    """Reconstrói a conversa a partir do histórico guardado no banco."""
    entrada: list[dict[str, Any]] = []
    for tipo, conteudo in ex.eventos:
        if tipo == "mensagem_usuario":
            entrada.append({"role": "user", "content": conteudo["texto"]})
        elif tipo == "saida_modelo":
            entrada.extend(conteudo["itens"])
        elif tipo == "resultado_ferramenta":
            entrada.append(
                {
                    "type": "function_call_output",
                    "call_id": conteudo["call_id"],
                    "output": conteudo["saida"],
                }
            )
    return entrada


def _rodar_ferramenta(
    ctx: Contexto,
    ex: _Execucao,
    chamada: dict[str, Any],
    ferramentas: dict[str, Ferramenta],
    config: Configuracao,
) -> None:
    ferramenta = ferramentas.get(chamada["nome"])
    if ferramenta is None:
        saida, ok = {"erro": f"Ferramenta desconhecida: {chamada['nome']}"}, False
    elif (erro := _validar(chamada["argumentos"], ferramenta.parametros)) is not None:
        saida, ok = {"erro": erro}, False
    else:
        try:
            saida, ok = ferramenta.executar(ctx, chamada["argumentos"]), True
        except Exception:  # a falha não vaza detalhes internos para o modelo
            saida, ok = {"erro": "Falha ao executar a ferramenta"}, False
    texto = _json(saida)
    if ferramenta is not None:
        if config.mascarador is not None and not ferramenta.precisa_dados_pessoais:
            texto = config.mascarador.mascarar(texto)
        if ferramenta.conteudo_externo:
            texto = envelopar_conteudo(ferramenta.nome, texto)
    _registrar(
        ctx.conexao, ex, "resultado_ferramenta",
        {"call_id": chamada["id"], "nome": chamada["nome"], "ok": ok, "saida": texto},
    )  # fmt: skip


def _processar(
    ctx: Contexto,
    ex: _Execucao,
    chamadas: list[dict[str, Any]],
    ferramentas: dict[str, Ferramenta],
    config: Configuracao,
) -> Resultado | None:
    """Executa em ordem. Para na primeira que exige aprovação e guarda as que restam."""
    for i, chamada in enumerate(chamadas):
        ferramenta = ferramentas.get(chamada["nome"])
        if ferramenta is not None and ferramenta.exige_aprovacao:
            pedido: dict[str, Any] = {"chamada": chamada, "restantes": chamadas[i + 1 :]}
            _registrar(ctx.conexao, ex, "aprovacao_pedida", pedido)
            _estado(ctx.conexao, ex, AGUARDANDO)
            return Resultado(ex.id, AGUARDANDO, pendente=pedido["chamada"])
        _rodar_ferramenta(ctx, ex, chamada, ferramentas, config)
    return None


def iniciar_execucao(
    conexao: psycopg.Connection,
    usuario: Usuario,
    *,
    cliente_id: UUID | None,
    workflow: str,
    pergunta: str,
    config: Configuracao,
) -> UUID:
    """Cria a execução ligada a um único cliente, escolhido pelo servidor, ou a nenhum."""
    exigir(usuario, Acao.USAR)
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        linha = conexao.execute(
            "INSERT INTO execucao (escritorio_id, cliente_id, workflow, modelo, teto_custo_usd,"
            " usuario_id) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (usuario.escritorio_id, cliente_id, workflow, config.modelo, config.teto_custo_usd,
             usuario.id),
        ).fetchone()  # fmt: skip
        assert linha is not None
        execucao_id: UUID = linha[0]
    ex = _carregar(conexao, usuario, execucao_id)
    if config.mascarador is not None:
        pergunta = config.mascarador.mascarar(pergunta)
    _registrar(conexao, ex, "mensagem_usuario", {"texto": pergunta})
    return execucao_id


def executar(
    conexao: psycopg.Connection,
    usuario: Usuario,
    execucao_id: UUID,
    *,
    config: Configuracao,
    modelo: Modelo,
    ferramentas: list[Ferramenta],
) -> Resultado:
    """Roda o laço até concluir, pausar para aprovação ou bater no teto de gasto."""
    ex = _carregar(conexao, usuario, execucao_id)
    if ex.estado != EM_ANDAMENTO:
        raise ExecucaoInvalida(f"A execução está '{ex.estado}' e não pode ser executada agora")
    registro = {f.nome: f for f in ferramentas}
    ctx = Contexto(conexao, usuario, ex.cliente_id, ex.id)
    esquemas = [f.esquema() for f in ferramentas]

    for _ in range(config.max_passos):
        if ex.custo >= ex.teto:
            return _interromper(conexao, ex)
        resposta = modelo.responder(
            modelo=config.modelo,
            instrucoes=f"{config.instrucoes}\n\n{AVISO_PARA_O_MODELO}",
            entrada=_entrada(ex),
            ferramentas=esquemas,
            max_tokens_saida=config.max_tokens_saida,
        )
        custo = config.precos.custo(resposta.tokens_entrada, resposta.tokens_saida)
        _registrar(
            conexao, ex, "saida_modelo", {"itens": resposta.itens, "texto": resposta.texto},
            resposta.tokens_entrada, resposta.tokens_saida, custo,
        )  # fmt: skip
        for call_id in resposta.chamadas_invalidas:
            _registrar(
                conexao, ex, "resultado_ferramenta",
                {"call_id": call_id, "nome": "?", "ok": False,
                 "saida": _json({"erro": "Argumentos inválidos"})},
            )  # fmt: skip
        if not resposta.chamadas and not resposta.chamadas_invalidas:
            _estado(conexao, ex, CONCLUIDA)
            return Resultado(ex.id, CONCLUIDA, texto=resposta.texto)
        if ex.custo >= ex.teto:
            return _interromper(conexao, ex)
        pausa = _processar(ctx, ex, _como_dicts(resposta.chamadas), registro, config)
        if pausa is not None:
            return pausa
    _registrar(conexao, ex, "erro", {"mensagem": "Limite de passos atingido"})
    _estado(conexao, ex, "falhou")
    return Resultado(ex.id, "falhou")


def _como_dicts(chamadas: list[ChamadaFerramenta]) -> list[dict[str, Any]]:
    return [{"id": c.id, "nome": c.nome, "argumentos": c.argumentos} for c in chamadas]


def _interromper(conexao: psycopg.Connection, ex: _Execucao) -> Resultado:
    _registrar(
        conexao, ex, "interrompida",
        {"motivo": "teto de gasto", "custo_usd": str(ex.custo), "teto_usd": str(ex.teto)},
    )  # fmt: skip
    _estado(conexao, ex, POR_CUSTO)
    return Resultado(ex.id, POR_CUSTO)


def decidir_aprovacao(
    conexao: psycopg.Connection,
    usuario: Usuario,
    execucao_id: UUID,
    *,
    aprovar: bool,
    ferramentas: list[Ferramenta],
    config: Configuracao,
    motivo: str | None = None,
) -> None:
    """Só o contador responsável decide. Depois, chame `executar` para retomar."""
    exigir(usuario, Acao.APROVAR)
    ex = _carregar(conexao, usuario, execucao_id)
    if ex.estado != AGUARDANDO:
        raise ExecucaoInvalida("A execução não está aguardando aprovação")
    pedido = next(c for t, c in reversed(ex.eventos) if t == "aprovacao_pedida")
    _registrar(
        conexao, ex, "aprovacao_decidida",
        {"aprovado": aprovar, "por": str(usuario.id), "motivo": motivo,
         "call_id": pedido["chamada"]["id"]},
    )  # fmt: skip
    registro = {f.nome: f for f in ferramentas}
    ctx = Contexto(conexao, usuario, ex.cliente_id, ex.id)
    chamada = pedido["chamada"]
    if aprovar:
        _rodar_ferramenta(ctx, ex, chamada, registro, config)
    else:
        _registrar(
            conexao, ex, "resultado_ferramenta",
            {"call_id": chamada["id"], "nome": chamada["nome"], "ok": False,
             "saida": _json({"erro": "O contador responsável recusou esta ação"})},
        )  # fmt: skip
    _estado(conexao, ex, EM_ANDAMENTO)
    # As demais chamadas da mesma resposta ainda precisam de resultado antes de continuar.
    pausa = _processar(ctx, ex, pedido["restantes"], registro, config)
    if pausa is not None:
        return


def marcar_falha(
    conexao: psycopg.Connection, usuario: Usuario, execucao_id: UUID, motivo: str
) -> None:
    """Para quem roda a execução em segundo plano: a queda fica registrada e a tela sabe."""
    ex = _carregar(conexao, usuario, execucao_id)
    if ex.estado == EM_ANDAMENTO:
        _registrar(conexao, ex, "erro", {"mensagem": motivo})
        _estado(conexao, ex, "falhou")


def historico(
    conexao: psycopg.Connection, usuario: Usuario, execucao_id: UUID
) -> Iterator[tuple[str, dict[str, Any]]]:
    return iter(_carregar(conexao, usuario, execucao_id).eventos)
