import copy
import json
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
import pytest
from banco import abrir_sessao
from banco.autenticacao import Papel, PermissaoNegada, Usuario, cadastrar_usuario

from agente.executor import (
    AGUARDANDO,
    CONCLUIDA,
    POR_CUSTO,
    Configuracao,
    Contexto,
    ExecucaoInvalida,
    Ferramenta,
    decidir_aprovacao,
    executar,
    historico,
    iniciar_execucao,
)
from agente.modelo import ChamadaFerramenta, Precos, RespostaModelo

SENHA = "uma-senha-longa-123"
PRECOS = Precos(Decimal("1"), Decimal("2"))  # fictícios: 1 e 2 dólares por milhão de tokens


class ModeloRoteirizado:
    def __init__(self, *respostas: RespostaModelo) -> None:
        self._respostas = list(respostas)
        self.chamadas: list[dict[str, Any]] = []

    def responder(self, **kw: Any) -> RespostaModelo:
        self.chamadas.append(copy.deepcopy(kw))
        return self._respostas.pop(0)


def _chama(call_id: str, nome: str, **args: Any) -> RespostaModelo:
    item = {"type": "function_call", "call_id": call_id, "name": nome,
            "arguments": json.dumps(args)}  # fmt: skip
    return RespostaModelo([item], None, [ChamadaFerramenta(call_id, nome, args)], 100, 50)


def _fala(texto: str) -> RespostaModelo:
    itens = [{"type": "message", "role": "assistant",
              "content": [{"type": "output_text", "text": texto}]}]  # fmt: skip
    return RespostaModelo(itens, texto, [], 100, 50)


def _config(teto: str = "10", **kw: Any) -> Configuracao:
    return Configuracao(
        modelo=kw.pop("modelo", "modelo-teste"), instrucoes="Seja objetivo.",
        precos=PRECOS, teto_custo_usd=Decimal(teto), **kw,
    )  # fmt: skip


@pytest.fixture()
def esc(conexao: psycopg.Connection) -> UUID:
    conexao.execute("RESET ROLE")
    linha = conexao.execute("INSERT INTO escritorio (nome) VALUES ('E') RETURNING id").fetchone()
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


def _usuario(con: psycopg.Connection, esc: UUID, email: str, papel: Papel) -> Usuario:
    uid = cadastrar_usuario(con, esc, email, email, papel, SENHA)
    return Usuario(uid, esc, email, email, papel)


@pytest.fixture()
def contador(conexao: psycopg.Connection, esc: UUID) -> Usuario:
    return _usuario(conexao, esc, "c@x.com", Papel.CONTADOR_RESPONSAVEL)


@pytest.fixture()
def analista(conexao: psycopg.Connection, esc: UUID) -> Usuario:
    return _usuario(conexao, esc, "a@x.com", Papel.USUARIO)


@pytest.fixture()
def clientes(conexao: psycopg.Connection, esc: UUID) -> tuple[UUID, UUID]:
    ids: list[UUID] = []
    for nome in ("Cliente 1", "Cliente 2"):
        with abrir_sessao(conexao, esc):
            cli = conexao.execute(
                "INSERT INTO cliente (escritorio_id, nome) VALUES (%s, %s) RETURNING id",
                (esc, nome),
            ).fetchone()
            assert cli is not None
            conexao.execute(
                "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho,"
                " competencia, hash_sha256, tamanho_bytes)"
                " VALUES (%s, %s, %s, 'balancete', 'k', '2027-01-01', repeat('a', 64), 1)",
                (esc, cli[0], f"balancete de {nome}"),
            )
            ids.append(cli[0])
    return ids[0], ids[1]


def _listar_documentos(ctx: Contexto, _args: dict[str, Any]) -> list[str]:
    with ctx.sessao() as con:
        return [r[0] for r in con.execute("SELECT nome FROM documento")]


LISTAR = Ferramenta("listar_documentos", "Lista os documentos do cliente", {"properties": {}},
                    _listar_documentos)  # fmt: skip


def test_resposta_simples_conclui_e_guarda_historico_e_custo(
    conexao: psycopg.Connection, analista: Usuario, clientes: tuple[UUID, UUID]
) -> None:
    modelo = ModeloRoteirizado(_fala("Olá"))
    eid = iniciar_execucao(conexao, analista, cliente_id=clientes[0], workflow="chat",
                           pergunta="Oi?", config=_config())  # fmt: skip
    r = executar(conexao, analista, eid, config=_config(), modelo=modelo, ferramentas=[])
    assert (r.estado, r.texto) == (CONCLUIDA, "Olá")
    tipos = [t for t, _ in historico(conexao, analista, eid)]
    assert tipos == ["mensagem_usuario", "saida_modelo"]
    with abrir_sessao(conexao, analista.escritorio_id):
        custo, modelo_gravado = conexao.execute(
            "SELECT custo_usd, modelo FROM execucao WHERE id = %s", (eid,)
        ).fetchone() or (None, None)
    assert custo == PRECOS.custo(100, 50) and modelo_gravado == "modelo-teste"


def test_modelo_e_configuravel(
    conexao: psycopg.Connection, analista: Usuario, clientes: tuple[UUID, UUID]
) -> None:
    cfg = _config(modelo="outro-modelo")
    modelo = ModeloRoteirizado(_fala("ok"))
    eid = iniciar_execucao(conexao, analista, cliente_id=clientes[0], workflow="w", pergunta="p",
                           config=cfg)  # fmt: skip
    executar(conexao, analista, eid, config=cfg, modelo=modelo, ferramentas=[])
    assert modelo.chamadas[0]["modelo"] == "outro-modelo"


def test_servidor_executa_a_ferramenta_so_com_dados_do_cliente_da_sessao(
    conexao: psycopg.Connection, analista: Usuario, clientes: tuple[UUID, UUID]
) -> None:
    c1, _ = clientes
    modelo = ModeloRoteirizado(_chama("c1", "listar_documentos"), _fala("feito"))
    eid = iniciar_execucao(conexao, analista, cliente_id=c1, workflow="chat", pergunta="docs?",
                           config=_config())  # fmt: skip
    r = executar(conexao, analista, eid, config=_config(), modelo=modelo, ferramentas=[LISTAR])
    assert r.estado == CONCLUIDA
    saida = next(c for t, c in historico(conexao, analista, eid) if t == "resultado_ferramenta")
    assert json.loads(saida["saida"]) == ["balancete de Cliente 1"]
    # O resultado voltou ao modelo na segunda chamada.
    assert modelo.chamadas[1]["entrada"][-1]["type"] == "function_call_output"


def test_modelo_nao_consegue_trocar_de_cliente(
    conexao: psycopg.Connection, analista: Usuario, clientes: tuple[UUID, UUID]
) -> None:
    c1, c2 = clientes
    modelo = ModeloRoteirizado(
        _chama("c1", "listar_documentos", cliente_id=str(c2)), _fala("não consegui")
    )
    eid = iniciar_execucao(conexao, analista, cliente_id=c1, workflow="chat", pergunta="p",
                           config=_config())  # fmt: skip
    executar(conexao, analista, eid, config=_config(), modelo=modelo, ferramentas=[LISTAR])
    res = next(c for t, c in historico(conexao, analista, eid) if t == "resultado_ferramenta")
    assert res["ok"] is False and "cliente_id" in res["saida"]
    assert "Cliente 2" not in res["saida"]
    # O esquema enviado ao modelo nem oferece cliente_id.
    esquema = modelo.chamadas[0]["ferramentas"][0]
    assert "cliente_id" not in esquema["parameters"].get("properties", {})
    assert esquema["parameters"]["additionalProperties"] is False


def test_ferramenta_desconhecida_ou_com_falha_nao_derruba_nem_vaza_detalhes(
    conexao: psycopg.Connection, analista: Usuario, clientes: tuple[UUID, UUID]
) -> None:
    def quebra(_ctx: Contexto, _a: dict[str, Any]) -> None:
        raise RuntimeError("senha-do-banco-123")

    modelo = ModeloRoteirizado(_chama("a", "inexistente"), _chama("b", "quebra"), _fala("seguindo"))
    ferr = Ferramenta("quebra", "d", {"properties": {}}, quebra)
    eid = iniciar_execucao(conexao, analista, cliente_id=clientes[0], workflow="w", pergunta="p",
                           config=_config())  # fmt: skip
    r = executar(conexao, analista, eid, config=_config(), modelo=modelo, ferramentas=[ferr])
    assert r.estado == CONCLUIDA
    resultados = [c for t, c in historico(conexao, analista, eid) if t == "resultado_ferramenta"]
    assert [x["ok"] for x in resultados] == [False, False]
    assert all("senha-do-banco" not in x["saida"] for x in resultados)


def _aprovavel() -> tuple[Ferramenta, list[str]]:
    executadas: list[str] = []

    def enviar(_ctx: Contexto, args: dict[str, Any]) -> str:
        executadas.append(args["texto"])
        return "enviado"

    ferr = Ferramenta(
        "enviar_comunicado", "Envia comunicado ao cliente",
        {"properties": {"texto": {"type": "string"}}, "required": ["texto"]},
        enviar, exige_aprovacao=True,
    )  # fmt: skip
    return ferr, executadas


def test_execucao_pausa_para_aprovacao_e_retoma_depois_de_aprovada(
    conexao: psycopg.Connection, analista: Usuario, contador: Usuario,
    clientes: tuple[UUID, UUID],
) -> None:  # fmt: skip
    ferr, executadas = _aprovavel()
    eid = iniciar_execucao(conexao, analista, cliente_id=clientes[0], workflow="w", pergunta="p",
                           config=_config())  # fmt: skip
    m1 = ModeloRoteirizado(_chama("x1", "enviar_comunicado", texto="Olá cliente"))
    pausada = executar(conexao, analista, eid, config=_config(), modelo=m1, ferramentas=[ferr])
    assert pausada.estado == AGUARDANDO and pausada.pendente is not None
    assert pausada.pendente["argumentos"] == {"texto": "Olá cliente"}
    assert executadas == []  # nada executou antes da decisão
    with pytest.raises(ExecucaoInvalida):  # não roda enquanto aguarda
        executar(conexao, analista, eid, config=_config(), modelo=m1, ferramentas=[ferr])
    with pytest.raises(PermissaoNegada):  # quem não é contador responsável não decide
        decidir_aprovacao(
            conexao,
            analista,
            eid,
            aprovar=True,
            ferramentas=[ferr],
            config=_config(),
        )
    assert executadas == []

    decidir_aprovacao(conexao, contador, eid, aprovar=True, ferramentas=[ferr], config=_config())
    assert executadas == ["Olá cliente"]
    # Retoma com um modelo novo: o histórico vem do banco, não da memória do processo.
    m2 = ModeloRoteirizado(_fala("Comunicado enviado"))
    final = executar(conexao, analista, eid, config=_config(), modelo=m2, ferramentas=[ferr])
    assert (final.estado, final.texto) == (CONCLUIDA, "Comunicado enviado")
    tipos_entrada = [i.get("type") or i.get("role") for i in m2.chamadas[0]["entrada"]]
    assert tipos_entrada == ["user", "function_call", "function_call_output"]
    decisao = next(c for t, c in historico(conexao, analista, eid) if t == "aprovacao_decidida")
    assert decisao["aprovado"] is True and decisao["por"] == str(contador.id)


def test_aprovacao_recusada_nao_executa_e_o_modelo_fica_sabendo(
    conexao: psycopg.Connection, analista: Usuario, contador: Usuario,
    clientes: tuple[UUID, UUID],
) -> None:  # fmt: skip
    ferr, executadas = _aprovavel()
    eid = iniciar_execucao(conexao, analista, cliente_id=clientes[0], workflow="w", pergunta="p",
                           config=_config())  # fmt: skip
    m1 = ModeloRoteirizado(_chama("x1", "enviar_comunicado", texto="t"))
    executar(conexao, analista, eid, config=_config(), modelo=m1, ferramentas=[ferr])
    decidir_aprovacao(
        conexao,
        contador,
        eid,
        aprovar=False,
        ferramentas=[ferr],
        config=_config(),
        motivo="agora não",
    )
    m2 = ModeloRoteirizado(_fala("Entendido"))
    executar(conexao, analista, eid, config=_config(), modelo=m2, ferramentas=[ferr])
    assert executadas == []
    ultimo = m2.chamadas[0]["entrada"][-1]
    assert ultimo["type"] == "function_call_output" and "recusou" in ultimo["output"]


def test_teto_de_gasto_interrompe_a_execucao(
    conexao: psycopg.Connection, analista: Usuario, clientes: tuple[UUID, UUID]
) -> None:
    # Cada resposta custa 0,0002 dólar; o teto é 0,0003, então só a segunda passa dele.
    cfg = _config(teto="0.0003")
    modelo = ModeloRoteirizado(*[_chama(f"c{i}", "listar_documentos") for i in range(10)])
    eid = iniciar_execucao(conexao, analista, cliente_id=clientes[0], workflow="w", pergunta="p",
                           config=cfg)  # fmt: skip
    r = executar(conexao, analista, eid, config=cfg, modelo=modelo, ferramentas=[LISTAR])
    assert r.estado == POR_CUSTO
    assert len(modelo.chamadas) == 2
    interrompida = next(c for t, c in historico(conexao, analista, eid) if t == "interrompida")
    assert interrompida["motivo"] == "teto de gasto"


def test_limite_de_passos_evita_laco_infinito(
    conexao: psycopg.Connection, analista: Usuario, clientes: tuple[UUID, UUID]
) -> None:
    cfg = _config(max_passos=3)
    modelo = ModeloRoteirizado(*[_chama(f"c{i}", "listar_documentos") for i in range(10)])
    eid = iniciar_execucao(conexao, analista, cliente_id=clientes[0], workflow="w", pergunta="p",
                           config=cfg)  # fmt: skip
    r = executar(conexao, analista, eid, config=cfg, modelo=modelo, ferramentas=[LISTAR])
    assert r.estado == "falhou" and len(modelo.chamadas) == 3


def test_historico_nao_muda_e_nao_vaza_para_outro_cliente(
    conexao: psycopg.Connection, analista: Usuario, clientes: tuple[UUID, UUID]
) -> None:
    c1, c2 = clientes
    eid = iniciar_execucao(conexao, analista, cliente_id=c1, workflow="w", pergunta="segredo",
                           config=_config())  # fmt: skip
    # A aplicação nem tem permissão de alterar ou apagar o histórico...
    for comando in (
        "UPDATE execucao_evento SET conteudo = '{}' WHERE execucao_id = %s",
        "DELETE FROM execucao_evento WHERE execucao_id = %s",
    ):
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege),
            abrir_sessao(conexao, analista.escritorio_id, c1),
        ):
            conexao.execute(comando, (eid,))
    # ... e nem o dono das tabelas consegue: o gatilho barra.
    conexao.execute("RESET ROLE")
    with pytest.raises(psycopg.errors.IntegrityConstraintViolation):
        conexao.execute("UPDATE execucao_evento SET conteudo = '{}' WHERE execucao_id = %s", (eid,))
    conexao.rollback()
    conexao.execute("SET ROLE agentico_app")
    with abrir_sessao(conexao, analista.escritorio_id, c2):
        assert conexao.execute("SELECT count(*) FROM execucao_evento").fetchone() == (0,)
        assert conexao.execute("SELECT count(*) FROM execucao").fetchone() == (0,)
