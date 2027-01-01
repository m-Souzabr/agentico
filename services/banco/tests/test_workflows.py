from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

import psycopg
import pytest

from banco import abrir_sessao
from banco import workflows as wf
from banco.artefatos import listar_pareceres, publicar_do_andamento
from banco.autenticacao import Papel, PermissaoNegada, Usuario, cadastrar_usuario
from banco.clientes import criar_cliente

SENHA = "uma-senha-longa-123"


@dataclass
class Cenario:
    contador: Usuario
    junior: Usuario
    de_fora: Usuario
    cliente: UUID
    cliente_sem_regime: UUID


def _usuario(con: psycopg.Connection, esc: UUID, email: str, papel: Papel) -> Usuario:
    uid = cadastrar_usuario(con, esc, email, email.split("@")[0], papel, SENHA)
    return Usuario(uid, esc, email, email.split("@")[0], papel)


@pytest.fixture()
def c(conexao: psycopg.Connection) -> Cenario:
    conexao.execute("RESET ROLE")
    a, b = (
        conexao.execute("INSERT INTO escritorio (nome) VALUES (%s) RETURNING id", (n,)).fetchone()[
            0
        ]  # type: ignore[index]
        for n in ("A", "B")
    )
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    contador = _usuario(conexao, a, "marcia@a.com", Papel.CONTADOR_RESPONSAVEL)
    junior = _usuario(conexao, a, "joao@a.com", Papel.USUARIO)
    de_fora = _usuario(conexao, b, "bia@b.com", Papel.CONTADOR_RESPONSAVEL)
    cli = criar_cliente(conexao, junior, nome="Padaria", cnpj="11222333000181", regime="simples")
    sem = criar_cliente(conexao, junior, nome="Mercado", cnpj="12ABC34501DE35", regime=None)
    return Cenario(contador, junior, de_fora, cli, sem)


def _arquivo(con: psycopg.Connection, u: Usuario, cliente: UUID, tipo: str) -> UUID:
    with abrir_sessao(con, u.escritorio_id, cliente):
        return con.execute(  # type: ignore[no-any-return,index]
            "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho, competencia,"
            " hash_sha256, tamanho_bytes) VALUES (%s, %s, %s, %s, 'k', '2027-02-01', %s, 1)"
            " RETURNING id",
            (u.escritorio_id, cliente, f"{tipo}.xlsx", tipo, uuid4().hex * 2),
        ).fetchone()[0]


def _nota(con: psycopg.Connection, u: Usuario, cliente: UUID) -> None:
    doc = _arquivo(con, u, cliente, "xml")
    with abrir_sessao(con, u.escritorio_id, cliente):
        con.execute(
            "INSERT INTO nota_fiscal (escritorio_id, cliente_id, documento_id, chave, modelo,"
            " serie,"
            " numero, emissao, situacao, importado_por) VALUES (%s, %s, %s, %s, '55', '1', '10',"
            " '2027-02-10', 'autorizada', %s)",
            (u.escritorio_id, cliente, doc, "1" * 44, u.id),
        )


def _tudo_pronto(con: psycopg.Connection, c: Cenario) -> None:
    _arquivo(con, c.junior, c.cliente, "balancete")
    _nota(con, c.junior, c.cliente)


def _rodar(con: psycopg.Connection, u: Usuario, andamento: UUID, numero: int) -> None:
    assert wf.iniciar_etapa(con, u, andamento, numero) == "reservada"
    wf.rodar_etapa(con, u, andamento, numero)


def _estado(con: psycopg.Connection, u: Usuario, andamento: UUID, numero: int) -> str:
    return wf.obter(con, u, andamento).etapas[numero - 1].estado


@pytest.fixture()
def executor_falso(monkeypatch: pytest.MonkeyPatch) -> None:
    """A etapa 2 da simulação, que vem de outra tarefa, aqui é um executor de mentira."""

    def analisar(ctx: wf.ContextoEtapa) -> wf.Resultado:
        return wf.Resultado(
            dados={"resultado": "ok"},
            arquivos=[{"id": "x", "nome": "balancete.xlsx"}],
            regras=[{"tributo": "CBS", "chave": "aliquota", "versao": "r1@2027-01-01"}],
        )

    monkeypatch.setitem(wf._EXECUTORES, ("simulacao", 2), analisar)


def _pronto_para_aprovar(con: psycopg.Connection, c: Cenario) -> UUID:
    _tudo_pronto(con, c)
    andamento, _ = wf.iniciar(con, c.junior, "simulacao", c.cliente)
    wf.responder(con, c.junior, andamento, "periodo", "2027-07")
    _rodar(con, c.junior, andamento, 1)
    _rodar(con, c.junior, andamento, 2)
    wf.concluir_etapa(con, c.contador, andamento, 3, "Conferi")
    con.commit()
    return andamento


# Catálogo e começo ------------------------------------------------------------------------------


def test_quatro_workflows_de_quatro_etapas_e_a_ultima_e_a_aprovacao() -> None:
    assert list(wf.CATALOGO) == [
        "simulacao",
        "revisao_notas",
        "conferencia",
        "plano_acao",
    ]
    for d in wf.CATALOGO.values():
        assert [e.numero for e in d.etapas] == [1, 2, 3, 4]
        assert d.etapas[3].aprovacao and d.etapas[3].quem == "contador"
        assert [e.quem for e in d.etapas[:3]] == ["agente", "agente", "contador"]


def test_comeca_com_quatro_etapas_pendentes_e_retoma_o_que_ja_esta_aberto(
    conexao: psycopg.Connection, c: Cenario
) -> None:
    id1, novo = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    assert novo and [e.estado for e in wf.obter(conexao, c.junior, id1).etapas] == ["pendente"] * 4
    id2, novo2 = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    assert (id2, novo2) == (id1, False)  # retomar, não começar outro
    outro, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente_sem_regime)
    assert outro != id1


def test_pede_cliente_quando_o_workflow_e_por_cliente_e_recusa_cliente_alheio(
    conexao: psycopg.Connection, c: Cenario
) -> None:
    with pytest.raises(wf.WorkflowInvalido, match="Escolha o cliente"):
        wf.iniciar(conexao, c.junior, "simulacao", None)
    with pytest.raises(wf.WorkflowInvalido, match="Workflow desconhecido"):
        wf.iniciar(conexao, c.junior, "x", None)
    with pytest.raises(wf.WorkflowInvalido, match="Cliente não encontrado"):
        wf.iniciar(conexao, c.de_fora, "simulacao", c.cliente)


# Primeira etapa: só pergunta o que não achou ----------------------------------------------------


def test_o_agente_acha_nos_arquivos_e_so_pergunta_o_que_falta(
    conexao: psycopg.Connection, c: Cenario
) -> None:
    _tudo_pronto(conexao, c)
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    _rodar(conexao, c.junior, a, 1)
    d = wf.obter(conexao, c.junior, a)
    # Regime, balancete e notas foram achados: a única pergunta é a que nenhum arquivo responde.
    assert [p.chave for p in d.perguntas] == ["periodo"]
    e1 = d.etapas[0]
    assert e1.estado == "aguardando_dados" and e1.resultado["pendencias"] == [
        "Responda: Primeiro mês do semestre analisado"
    ]
    assert (
        e1.resultado["regime"] == "simples"
        and e1.resultado["balancete"] == 1
        and e1.resultado["notas"] == 1
    )
    wf.responder(conexao, c.junior, a, "periodo", " 2027-07 ")
    _rodar(conexao, c.junior, a, 1)
    e1 = wf.obter(conexao, c.junior, a).etapas[0]
    assert e1.estado == "concluida" and e1.resultado["periodo"] == "2027-07"


def test_sem_regime_no_cadastro_pergunta_o_regime_e_sem_arquivo_manda_enviar(
    conexao: psycopg.Connection, c: Cenario
) -> None:
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente_sem_regime)
    _rodar(conexao, c.junior, a, 1)
    d = wf.obter(conexao, c.junior, a)
    assert {p.chave for p in d.perguntas} == {"periodo", "regime"}
    assert d.etapas[0].resultado["pendencias"] == [
        "Responda: Regime tributário do cliente",
        "Envie o balancete na página do cliente",
        "Importe os XML das notas na página do cliente",
        "Responda: Primeiro mês do semestre analisado",
    ]


def test_respostas_sao_validadas_pelo_formato(conexao: psycopg.Connection, c: Cenario) -> None:
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente_sem_regime)
    _rodar(conexao, c.junior, a, 1)
    with pytest.raises(wf.WorkflowInvalido, match="regime da lista"):
        wf.responder(conexao, c.junior, a, "regime", "mei")
    with pytest.raises(wf.WorkflowInvalido, match="Escreva"):
        wf.responder(conexao, c.junior, a, "periodo", "   ")
    with pytest.raises(wf.WorkflowInvalido, match="desconhecida"):
        wf.responder(conexao, c.junior, a, "qualquer", "x")
    wf.responder(conexao, c.junior, a, "regime", "real")
    c2, _ = wf.iniciar(conexao, c.junior, "conferencia", c.cliente)
    _rodar(conexao, c.junior, c2, 1)
    with pytest.raises(wf.WorkflowInvalido, match="AAAA-MM"):
        wf.responder(conexao, c.junior, c2, "competencia", "03/2027")
    p, _ = wf.iniciar(conexao, c.junior, "plano_acao", c.cliente)
    with pytest.raises(wf.WorkflowInvalido, match="AAAA-MM-DD"):
        wf.responder(conexao, c.junior, p, "prazo_comunicado", "amanhã")


def test_de_onde_veio_registra_os_arquivos_usados(conexao: psycopg.Connection, c: Cenario) -> None:
    _tudo_pronto(conexao, c)
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    _rodar(conexao, c.junior, a, 1)
    (arq,) = wf.obter(conexao, c.junior, a).etapas[0].arquivos
    assert (arq["nome"], arq["tipo"], arq["competencia"]) == (
        "balancete.xlsx",
        "balancete",
        "2027-02-01",
    )
    assert len(arq["hash"]) == 64


# Tarefa longa -----------------------------------------------------------------------------------


def test_etapa_sem_executor_fica_indisponivel_e_diz_qual_tarefa_entrega(
    conexao: psycopg.Connection, c: Cenario
) -> None:
    _tudo_pronto(conexao, c)
    a, _ = wf.iniciar(conexao, c.junior, "conferencia", c.cliente)
    wf.responder(conexao, c.junior, a, "competencia", "2027-02")
    _rodar(conexao, c.junior, a, 1)
    assert wf.iniciar_etapa(conexao, c.junior, a, 2) == "indisponivel"
    e2 = wf.obter(conexao, c.junior, a).etapas[1]
    assert e2.estado == "indisponivel" and e2.erro == "Esta etapa entra com a tarefa #56"


def test_etapa_so_roda_depois_da_anterior_e_so_se_for_do_agente(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    with pytest.raises(wf.EstadoIncompativel, match="Conclua antes a etapa 1"):
        wf.iniciar_etapa(conexao, c.junior, a, 2)
    with pytest.raises(wf.WorkflowInvalido, match="não é do agente"):
        wf.iniciar_etapa(conexao, c.junior, a, 3)


def test_tarefa_sobrevive_a_reinicio_do_servidor(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    _tudo_pronto(conexao, c)
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    wf.responder(conexao, c.junior, a, "periodo", "2027-07")
    _rodar(conexao, c.junior, a, 1)
    assert wf.iniciar_etapa(conexao, c.junior, a, 2) == "reservada"  # ...e o servidor cai aqui
    assert _estado(conexao, c.junior, a, 2) == "em_execucao"
    assert wf.etapas_vencidas(conexao, c.junior) == []  # a reserva ainda vale
    assert wf.iniciar_etapa(conexao, c.junior, a, 2) == "ja_rodando"  # outro pedido não duplica
    with abrir_sessao(conexao, c.junior.escritorio_id):  # passou o prazo sem ninguém terminar
        conexao.execute(
            "UPDATE workflow_etapa SET reservada_ate = now() - interval '1 minute' WHERE numero = 2"
        )
    assert wf.etapas_vencidas(conexao, c.junior) == [(a, 2)]
    assert wf.iniciar_etapa(conexao, c.junior, a, 2) == "reservada"  # outro processo retoma
    wf.rodar_etapa(conexao, c.junior, a, 2)
    e2 = wf.obter(conexao, c.junior, a).etapas[1]
    assert e2.estado == "concluida" and e2.resultado == {"resultado": "ok"}
    with abrir_sessao(conexao, c.junior.escritorio_id):
        assert conexao.execute(
            "SELECT tentativas FROM workflow_etapa WHERE numero = 2"
        ).fetchone() == (2,)
    assert wf.etapas_vencidas(conexao, c.junior) == []


def test_falha_da_etapa_vira_estado_com_mensagem_e_pode_tentar_de_novo(
    conexao: psycopg.Connection, c: Cenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    def quebra(ctx: wf.ContextoEtapa) -> wf.Resultado:
        raise RuntimeError("segredo interno")

    monkeypatch.setitem(wf._EXECUTORES, ("simulacao", 2), quebra)
    _tudo_pronto(conexao, c)
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    wf.responder(conexao, c.junior, a, "periodo", "2027-07")
    _rodar(conexao, c.junior, a, 1)
    _rodar(conexao, c.junior, a, 2)
    e2 = wf.obter(conexao, c.junior, a).etapas[1]
    assert (
        e2.estado == "falhou" and e2.erro == "Não foi possível concluir (RuntimeError)"
    )  # sem vazar o detalhe
    monkeypatch.setitem(wf._EXECUTORES, ("simulacao", 2), lambda ctx: wf.Resultado())
    _rodar(conexao, c.junior, a, 2)
    assert _estado(conexao, c.junior, a, 2) == "concluida"


def test_rodar_de_novo_uma_etapa_faz_o_contador_rever_a_seguinte(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    a = _pronto_para_aprovar(conexao, c)
    assert _estado(conexao, c.junior, a, 3) == "concluida"
    _rodar(conexao, c.junior, a, 2)
    assert _estado(conexao, c.junior, a, 3) == "pendente"


# Salvar e sair ----------------------------------------------------------------------------------


def test_salvar_e_sair_guarda_o_ponto_e_outra_pessoa_retoma(
    conexao: psycopg.Connection, c: Cenario
) -> None:
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    wf.salvar(
        conexao,
        c.junior,
        a,
        anotacoes="Falta confirmar a receita com o cliente",
        premissas={"cenario": "base"},
    )
    conexao.commit()
    conexao.rollback()  # como se a conexão tivesse caído: o que vale é o que está no banco
    d = wf.obter(conexao, c.contador, a)
    assert d.andamento.anotacoes == "Falta confirmar a receita com o cliente"
    assert d.andamento.premissas == {"cenario": "base"}
    (r,) = [x for x in wf.listar(conexao, c.contador) if x.id == a]
    assert (r.workflow, r.cliente_nome, r.situacao, r.etapa_atual) == (
        "simulacao",
        "Padaria",
        "em_andamento",
        1,
    )


def test_anotacoes_longas_demais_sao_recusadas(conexao: psycopg.Connection, c: Cenario) -> None:
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    with pytest.raises(wf.WorkflowInvalido, match="longas demais"):
        wf.salvar(conexao, c.junior, a, anotacoes="x" * 5001)


# Aprovação do contador --------------------------------------------------------------------------


def test_aprovacao_bloqueada_enquanto_ha_pendencia_e_diz_o_motivo(
    conexao: psycopg.Connection, c: Cenario
) -> None:
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    d = wf.obter(conexao, c.contador, a)
    assert not d.pode_aprovar
    assert (
        d.motivos_bloqueio[0] == "A etapa 1 (Reunir os arquivos do cliente) ainda não foi concluída"
    )
    assert "Falta responder: Primeiro mês do semestre analisado" in d.motivos_bloqueio
    with pytest.raises(wf.EstadoIncompativel, match="Ainda não dá para aprovar: A etapa 1"):
        wf.aprovar(conexao, c.contador, a)


def test_so_o_contador_responsavel_aprova_e_isso_vale_ate_no_banco(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    a = _pronto_para_aprovar(conexao, c)
    d = wf.obter(conexao, c.junior, a)
    assert (
        d.motivos_bloqueio == [] and not d.pode_aprovar
    )  # sem pendência, mas quem vê não é o contador
    with pytest.raises(PermissaoNegada):
        wf.aprovar(conexao, c.junior, a)
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        abrir_sessao(conexao, c.junior.escritorio_id),
    ):
        conexao.execute(
            "INSERT INTO workflow_decisao (andamento_id, escritorio_id, cliente_id, decisao,"
            " usuario_id,"
            " versao_premissas) VALUES (%s, %s, %s, 'aprovado', %s, 1)",
            (a, c.junior.escritorio_id, c.cliente, c.junior.id),
        )
    conexao.rollback()
    assert wf.obter(conexao, c.contador, a).pode_aprovar


def test_aprovar_registra_responsavel_data_e_decisao(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    a = _pronto_para_aprovar(conexao, c)
    wf.aprovar(conexao, c.contador, a)
    d = wf.obter(conexao, c.contador, a)
    assert d.situacao == "aprovado" and d.andamento.estado == "aprovado"
    (dec,) = d.decisoes
    assert (dec.decisao, dec.usuario, dec.versao_premissas) == (
        "aprovado",
        "marcia",
        1,
    ) and dec.criado_em
    e4 = d.etapas[3]
    assert e4.estado == "concluida" and e4.concluida_por == "marcia" and e4.concluida_em
    with pytest.raises(wf.EstadoIncompativel, match="já está aprovado"):
        wf.aprovar(conexao, c.contador, a)


def test_o_banco_nao_deixa_aprovar_com_etapa_incompleta(
    conexao: psycopg.Connection, c: Cenario
) -> None:
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    with (
        pytest.raises(psycopg.errors.IntegrityConstraintViolation),
        abrir_sessao(conexao, c.junior.escritorio_id),
    ):
        conexao.execute("UPDATE workflow_andamento SET estado = 'aprovado' WHERE id = %s", (a,))
    conexao.rollback()


def test_devolver_exige_comentario_e_volta_o_trabalho_para_ajuste(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    a = _pronto_para_aprovar(conexao, c)
    with pytest.raises(wf.WorkflowInvalido, match="o que precisa ser ajustado"):
        wf.devolver(conexao, c.contador, a, "  ")
    wf.devolver(conexao, c.contador, a, "Refazer com a receita do ano fechado")
    d = wf.obter(conexao, c.contador, a)
    assert d.etapas[2].estado == "pendente" and d.situacao == "em_andamento"
    assert [(x.decisao, x.comentario) for x in d.decisoes] == [
        ("devolvido", "Refazer com a receita do ano fechado")
    ]
    with pytest.raises(wf.EstadoIncompativel, match="chegou à aprovação"):
        wf.devolver(conexao, c.contador, a, "de novo")  # não há o que devolver: falta a etapa 3
    wf.concluir_etapa(conexao, c.contador, a, 3)
    wf.aprovar(conexao, c.contador, a)  # depois do ajuste, aprova normalmente
    assert [x.decisao for x in wf.obter(conexao, c.contador, a).decisoes] == [
        "devolvido",
        "aprovado",
    ]


def test_so_o_contador_responsavel_devolve(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    a = _pronto_para_aprovar(conexao, c)
    with pytest.raises(PermissaoNegada):
        wf.devolver(conexao, c.junior, a, "x")
    with pytest.raises(PermissaoNegada):
        wf.desfazer_aprovacao(conexao, c.junior, a, "x")


def test_desfazer_exige_motivo_e_fica_registrado(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    a = _pronto_para_aprovar(conexao, c)
    with pytest.raises(wf.EstadoIncompativel, match="não está aprovado"):
        wf.desfazer_aprovacao(conexao, c.contador, a, "x")
    wf.aprovar(conexao, c.contador, a)
    with pytest.raises(wf.WorkflowInvalido, match="Escreva o motivo"):
        wf.desfazer_aprovacao(conexao, c.contador, a, "")
    wf.desfazer_aprovacao(conexao, c.contador, a, "Cliente mandou o balancete novo")
    d = wf.obter(conexao, c.contador, a)
    assert d.andamento.estado == "em_andamento" and d.etapas[3].estado == "pendente"
    assert [(x.decisao, x.usuario) for x in d.decisoes] == [
        ("aprovado", "marcia"),
        ("desfeito", "marcia"),
    ]
    assert d.decisoes[1].comentario == "Cliente mandou o balancete novo"


def test_mudar_uma_premissa_derruba_a_aprovacao_e_pede_nova(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    a = _pronto_para_aprovar(conexao, c)
    wf.aprovar(conexao, c.contador, a)
    wf.salvar(conexao, c.junior, a, anotacoes="só uma nota")  # anotação não é premissa
    assert wf.obter(conexao, c.contador, a).andamento.estado == "aprovado"
    wf.responder(conexao, c.junior, a, "periodo", "2027-07")  # mesma resposta: nada muda
    assert wf.obter(conexao, c.contador, a).andamento.estado == "aprovado"
    wf.responder(conexao, c.junior, a, "periodo", "2028-01")  # resposta nova é premissa nova
    d = wf.obter(conexao, c.contador, a)
    assert d.andamento.estado == "em_andamento" and d.andamento.versao_premissas == 2
    assert [x.decisao for x in d.decisoes] == ["aprovado", "invalidado"]
    assert (
        "Alterada" not in d.decisoes[1].comentario
        and "Nova aprovação necessária" in d.decisoes[1].comentario
    )
    # O que foi calculado usou a resposta antiga: sem refazer, não aprova.
    assert [e.estado for e in d.etapas] == ["pendente"] * 4
    conexao.commit()
    with pytest.raises(wf.EstadoIncompativel):
        wf.aprovar(conexao, c.contador, a)
    conexao.rollback()
    _rodar(conexao, c.junior, a, 1)
    _rodar(conexao, c.junior, a, 2)
    wf.concluir_etapa(conexao, c.contador, a, 3, "")
    wf.aprovar(conexao, c.contador, a)
    wf.salvar(conexao, c.junior, a, premissas={"cenario": "otimista"})
    d = wf.obter(conexao, c.contador, a)
    assert d.andamento.estado == "em_andamento" and d.andamento.versao_premissas == 3
    assert [x.decisao for x in d.decisoes][-1] == "invalidado"
    assert d.decisoes[-1].usuario == "joao"  # fica registrado quem mexeu


def test_nada_sai_sem_a_aprovacao_vigente(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    a = _pronto_para_aprovar(conexao, c)
    with pytest.raises(wf.NaoAprovado):
        wf.exigir_aprovado(conexao, c.contador, a)
    wf.aprovar(conexao, c.contador, a)
    assert wf.exigir_aprovado(conexao, c.contador, a).id == a
    wf.desfazer_aprovacao(conexao, c.contador, a, "revisar")
    with pytest.raises(wf.NaoAprovado):
        wf.exigir_aprovado(conexao, c.contador, a)
    wf.aprovar(conexao, c.contador, a)
    wf.salvar(conexao, c.junior, a, premissas={"x": "1"})
    with pytest.raises(wf.NaoAprovado):
        wf.exigir_aprovado(conexao, c.contador, a)


def test_a_carteira_mostra_o_que_espera_aprovacao(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    assert wf.aguardando_aprovacao(conexao, c.contador) == []
    a = _pronto_para_aprovar(conexao, c)
    wf.iniciar(conexao, c.junior, "revisao_notas", c.cliente)  # outro, ainda no começo
    (pendente,) = wf.aguardando_aprovacao(conexao, c.contador)
    assert (pendente.id, pendente.cliente_nome, pendente.etapa_atual) == (a, "Padaria", 4)
    wf.aprovar(conexao, c.contador, a)
    assert wf.aguardando_aprovacao(conexao, c.contador) == []


def test_concluir_etapa_do_contador_pede_a_anterior_e_as_respostas(
    conexao: psycopg.Connection, c: Cenario
) -> None:
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    with pytest.raises(wf.EstadoIncompativel, match="Conclua antes a etapa 2"):
        wf.concluir_etapa(conexao, c.contador, a, 3)
    with pytest.raises(wf.WorkflowInvalido, match="decisão do contador"):
        wf.concluir_etapa(conexao, c.contador, a, 2)
    with pytest.raises(wf.WorkflowInvalido, match="decisão do contador"):
        wf.concluir_etapa(conexao, c.contador, a, 4)  # a 4 é a aprovação, não "concluir"


# Isolamento e histórico -------------------------------------------------------------------------


def test_outro_escritorio_nao_ve_nem_mexe(conexao: psycopg.Connection, c: Cenario) -> None:
    a, _ = wf.iniciar(conexao, c.junior, "simulacao", c.cliente)
    assert wf.listar(conexao, c.de_fora) == []
    for chamada in (
        lambda: wf.obter(conexao, c.de_fora, a),
        lambda: wf.responder(conexao, c.de_fora, a, "periodo", "2027-07"),
        lambda: wf.salvar(conexao, c.de_fora, a, anotacoes="x"),
        lambda: wf.aprovar(conexao, c.de_fora, a),
        lambda: wf.iniciar_etapa(conexao, c.de_fora, a, 1),
    ):
        with pytest.raises(wf.WorkflowNaoEncontrado):
            chamada()


def test_etapa_do_agente_so_ve_o_cliente_do_andamento(
    conexao: psycopg.Connection, c: Cenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    _arquivo(conexao, c.junior, c.cliente_sem_regime, "balancete")
    _nota(conexao, c.junior, c.cliente_sem_regime)
    vistos: list[int] = []

    def espiar(ctx: wf.ContextoEtapa) -> wf.Resultado:
        vistos.append(ctx.con.execute("SELECT count(*) FROM cliente").fetchone()[0])  # type: ignore[index]
        return wf.Resultado()

    monkeypatch.setitem(wf._EXECUTORES, ("revisao_notas", 1), espiar)
    a, _ = wf.iniciar(conexao, c.junior, "revisao_notas", c.cliente)
    _rodar(conexao, c.junior, a, 1)
    assert vistos == [1]  # dois clientes no escritório, mas a etapa enxerga só o do andamento


def test_o_registro_de_decisoes_so_cresce(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None
) -> None:
    a = _pronto_para_aprovar(conexao, c)
    wf.aprovar(conexao, c.contador, a)
    conexao.commit()
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        abrir_sessao(conexao, c.contador.escritorio_id),
    ):
        conexao.execute("UPDATE workflow_decisao SET comentario = 'x'")
    conexao.rollback()
    conexao.execute("RESET ROLE")
    for comando in ("UPDATE workflow_decisao SET comentario = 'x'", "DELETE FROM workflow_decisao"):
        with pytest.raises(psycopg.errors.IntegrityConstraintViolation):
            conexao.execute(comando)
        conexao.rollback()
        conexao.execute("RESET ROLE")


def test_o_que_a_aprovacao_produz_entra_junto_ou_nada_e_aprovado(
    conexao: psycopg.Connection, c: Cenario, executor_falso: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def quebrar(*_: object) -> None:
        raise wf.WorkflowInvalido("não deu")

    a = _pronto_para_aprovar(conexao, c)
    monkeypatch.setitem(wf._AO_APROVAR, "simulacao", quebrar)
    with pytest.raises(wf.WorkflowInvalido):
        wf.aprovar(conexao, c.contador, a)
    assert wf.obter(conexao, c.contador, a).andamento.estado == "em_andamento"

    def publicar(con: psycopg.Connection, u: Usuario, x: wf.Andamento, _: object) -> None:
        assert x.cliente_id
        publicar_do_andamento(
            con, u, andamento_id=x.id, cliente_id=x.cliente_id, titulo="P", conteudo_md="# P",
            competencia=date(2027, 7, 1), fontes=["b.xlsx"], regras=[], validade=None,
        )  # fmt: skip

    monkeypatch.setitem(wf._AO_APROVAR, "simulacao", publicar)
    wf.aprovar(conexao, c.contador, a)
    (p,) = listar_pareceres(conexao, c.contador)
    assert (p.estado, p.versao) == ("aprovado", 1)
    wf.desfazer_aprovacao(conexao, c.contador, a, "mudou")
    assert listar_pareceres(conexao, c.contador)[0].estado == "revisar"
    wf.aprovar(conexao, c.contador, a)  # nova versão do mesmo parecer
    (p,) = listar_pareceres(conexao, c.contador)
    assert (p.estado, p.versao) == ("aprovado", 2)
