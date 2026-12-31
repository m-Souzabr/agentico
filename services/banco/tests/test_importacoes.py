from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest

from banco import abrir_sessao
from banco.armazenamento import ArmazenamentoLocal
from banco.autenticacao import Papel, Usuario, cadastrar_usuario
from banco.clientes import criar_cliente, listar_clientes, obter_cliente
from banco.documentos import enviar_documento, listar_documentos
from banco.importacoes import (
    ArquivoParaImportar,
    Empresa,
    EmpresaParaImportar,
    ImportacaoInvalida,
    ImportacaoNaoEncontrada,
    abrir_importacao,
    adicionar,
    descartar,
    desfazer,
    importacao_aberta,
    incluir_arquivo,
    incluir_empresas,
    ler_na_pagina_do_cliente,
    ligar_arquivo,
    mudar_empresa,
    numeros_do_cliente,
    obter_importacao,
    remover_arquivo,
    responder_conta,
    ultima_adicionada,
)

A, B, C = "11222333000181", "55666777000181", "99888777000100"
OUT, NOV = date(2026, 10, 1), date(2026, 11, 1)


class Cena:
    """Atalhos com a conexão, o usuário e o armazenamento de um escritório."""

    def __init__(self, con: psycopg.Connection, usuario: Usuario, arm: ArmazenamentoLocal) -> None:
        self.con, self.u, self.arm = con, usuario, arm
        self.id = abrir_importacao(con, usuario)

    def enviar(self, arquivo: ArquivoParaImportar) -> None:
        incluir_arquivo(self.con, self.arm, self.u, self.id, arquivo)

    def empresa(self, cnpj: str = A) -> Empresa:
        return next(
            e for e in obter_importacao(self.con, self.u, self.id).empresas if e.cnpj == cnpj
        )

    def adicionar(self) -> None:
        adicionar(self.con, self.arm, self.u, self.id)

    def pendencias(self) -> list[str]:
        return obter_importacao(self.con, self.u, self.id).pendencias


def _usuario(con: psycopg.Connection, email: str) -> Usuario:
    con.execute("RESET ROLE")
    linha = con.execute("INSERT INTO escritorio (nome) VALUES ('E') RETURNING id").fetchone()
    con.execute("SET ROLE agentico_app")
    con.commit()
    assert linha is not None
    uid = cadastrar_usuario(con, linha[0], email, "U", Papel.USUARIO, "uma-senha-longa-123")
    return Usuario(uid, linha[0], email, "U", Papel.USUARIO)


@pytest.fixture()
def cena(conexao: psycopg.Connection, tmp_path: Path) -> Cena:
    return Cena(conexao, _usuario(conexao, "a@x.com"), ArmazenamentoLocal(tmp_path))


def _valor(v: str, aproximado: bool = False) -> dict[str, Any]:
    return {"valor": v, "origem": "linha 1", "aproximado": aproximado}


def balancete(
    cnpj: str | None = A,
    mes: date = OUT,
    receita: str | None = "1000.00",
    duvidas: Any = (),
    nome: str = "b.xls",
) -> ArquivoParaImportar:
    dados = {
        "receita": _valor(receita) if receita else None,
        "compras": _valor("400.00", True),
        "folha": _valor("200.00", True),
        "fecha": True,
        "avisos": [],
        "duvidas": [{"codigo": c, "nome": n, "valor": v} for c, n, v in duvidas],
    }
    conteudo = f"{cnpj}{mes}{receita}{nome}".encode()
    return ArquivoParaImportar(nome, "balancete", conteudo, "Empresa Fictícia", cnpj, mes, dados)


def pgdas(receita: str = "1000.00", folha: str = "250.00", mes: date = OUT) -> ArquivoParaImportar:
    dados = {"receita": _valor(receita), "folha": _valor(folha), "avisos": []}
    conteudo = f"pgdas{receita}{folha}{mes}".encode()
    return ArquivoParaImportar(
        "p.pdf", "pgdas", conteudo, "Empresa Fictícia", A, mes, dados, "simples"
    )


BONIFICACAO = [("515", "BONIFICAÇÕES RECEBIDAS", "50.00")]


def test_abrir_de_novo_retoma_a_mesma_importacao(cena: Cena) -> None:
    assert abrir_importacao(cena.con, cena.u) == cena.id
    aberta = importacao_aberta(cena.con, cena.u)
    assert aberta is not None and aberta.id == cena.id
    descartar(cena.con, cena.u, cena.id)
    assert importacao_aberta(cena.con, cena.u) is None
    assert abrir_importacao(cena.con, cena.u) != cena.id


def test_relacao_marca_novas_e_ativas_e_nao_repete_quem_ja_e_cliente(cena: Cena) -> None:
    criar_cliente(cena.con, cena.u, nome="Já Cliente", cnpj=A, regime="real")
    lista = [
        EmpresaParaImportar(A, "Nome no Domínio", "simples"),
        EmpresaParaImportar(B, "Nova", "simples"),
        EmpresaParaImportar(C, "Fechada", None, "Baixada", ativa=False),
        EmpresaParaImportar("11222333000182", "Errada"),
    ]
    avisos = incluir_empresas(cena.con, cena.u, cena.id, lista)
    assert avisos == ["Errada: Os dígitos verificadores do CNPJ não conferem."]
    assert (cena.empresa(A).ja_na_carteira, cena.empresa(A).escolhida) == (True, False)
    assert (cena.empresa(A).nome, cena.empresa(A).regime) == ("Já Cliente", "real")
    assert cena.empresa(B).escolhida and not cena.empresa(C).escolhida
    mudar_empresa(cena.con, cena.u, cena.id, cena.empresa(B).id, escolhida=False)
    incluir_empresas(cena.con, cena.u, cena.id, lista)  # reenviar não desfaz a escolha
    assert len(obter_importacao(cena.con, cena.u, cena.id).empresas) == 3
    assert not cena.empresa(B).escolhida
    with pytest.raises(ImportacaoInvalida, match="Escolha ao menos uma empresa"):
        cena.adicionar()


def test_adicionar_cria_cliente_guarda_original_e_numeros(cena: Cena) -> None:
    cena.enviar(balancete())
    cena.enviar(balancete(mes=NOV, receita="1100.00"))
    incluir_empresas(
        cena.con, cena.u, cena.id, [EmpresaParaImportar(B, "Só cadastro", "presumido")]
    )
    mudar_empresa(cena.con, cena.u, cena.id, cena.empresa(A).id, regime="simples")
    cena.adicionar()
    clientes = {c.cnpj: c for c in listar_clientes(cena.con, cena.u)}
    assert (clientes[A].regime, clientes[A].sem_estimativa) == ("simples", False)
    assert (clientes[B].regime, clientes[B].sem_estimativa) == ("presumido", True)
    assert [d.competencia for d in listar_documentos(cena.con, cena.u, clientes[A].id)] == [
        OUT,
        NOV,
    ]
    numeros = numeros_do_cliente(cena.con, cena.u, clientes[A].id)
    assert [n.receita for n in numeros] == [Decimal("1000.00"), Decimal("1100.00")]
    assert numeros[0].detalhes["aproximados"] == ["compras", "folha"]
    assert importacao_aberta(cena.con, cena.u) is None
    ultima = ultima_adicionada(cena.con, cena.u)
    assert ultima is not None and ultima.id == cena.id
    with pytest.raises(ImportacaoInvalida, match="já foi encerrada"):
        cena.adicionar()


def test_pgdas_traz_a_folha_oficial_e_aponta_receita_diferente(cena: Cena) -> None:
    cena.enviar(balancete())
    cena.enviar(pgdas(receita="1200.00"))
    empresa = cena.empresa()
    (mes,) = empresa.meses
    assert empresa.regime == "simples"
    assert (mes.receita, mes.folha) == (Decimal("1000.00"), Decimal("250.00"))
    assert mes.aproximados == ["compras"]
    assert mes.avisos == [
        "A receita do balancete difere da declarada no PGDAS-D (diferença de R$ -200,00)."
    ]


def test_so_o_pgdas_da_receita_mas_nao_estimativa(cena: Cena) -> None:
    cena.enviar(pgdas())
    empresa = cena.empresa()
    assert empresa.meses[0].receita == Decimal("1000.00") and empresa.meses[0].compras is None
    assert not empresa.tem_balancete


def test_conta_duvidosa_bloqueia_e_a_resposta_vale_no_mes_seguinte(cena: Cena) -> None:
    cena.enviar(balancete(duvidas=BONIFICACAO))
    assert cena.pendencias() == ["Responda sobre 1 conta de Empresa Fictícia na etapa 3."]
    with pytest.raises(ImportacaoInvalida, match="Responda sobre"):
        cena.adicionar()
    eid = cena.empresa().id
    responder_conta(
        cena.con, cena.u, cena.id, eid, "515", "BONIFICAÇÕES RECEBIDAS", "outra_receita"
    )
    assert cena.empresa().meses[0].receita == Decimal("1000.00")
    responder_conta(cena.con, cena.u, cena.id, eid, "515", "BONIFICAÇÕES RECEBIDAS", "venda")
    assert cena.empresa().meses[0].receita == Decimal("1050.00")
    cena.adicionar()

    cena.id = abrir_importacao(cena.con, cena.u)
    cena.enviar(balancete(mes=NOV, duvidas=BONIFICACAO))
    assert cena.pendencias() == []
    assert cena.empresa().ja_na_carteira and cena.empresa().escolhida
    assert cena.empresa().meses[0].receita == Decimal("1050.00")


def test_responder_so_o_que_foi_perguntado(cena: Cena) -> None:
    cena.enviar(balancete(duvidas=BONIFICACAO))
    eid = cena.empresa().id
    with pytest.raises(ImportacaoInvalida, match="não está em dúvida"):
        responder_conta(cena.con, cena.u, cena.id, eid, "1", "CAIXA", "venda")
    with pytest.raises(ImportacaoInvalida, match="Resposta inválida"):
        responder_conta(cena.con, cena.u, cena.id, eid, "515", "BONIFICAÇÕES RECEBIDAS", "talvez")


def test_arquivo_sem_cnpj_espera_a_pessoa_dizer_de_quem_e(cena: Cena) -> None:
    criar_cliente(cena.con, cena.u, nome="Da Carteira", cnpj=B, regime=None)
    cena.enviar(balancete(cnpj=None))
    arquivo = obter_importacao(cena.con, cena.u, cena.id).arquivos[0]
    assert "Diga de qual empresa é o arquivo b.xls." in cena.pendencias()
    with pytest.raises(ImportacaoInvalida, match="Escolha uma empresa"):
        ligar_arquivo(cena.con, cena.u, cena.id, arquivo.id, C)
    ligar_arquivo(cena.con, cena.u, cena.id, arquivo.id, "55.666.777/0001-81")
    assert cena.pendencias() == []
    assert cena.empresa(B).nome == "Da Carteira" and cena.empresa(B).escolhida
    with pytest.raises(ImportacaoInvalida, match="já está ligado"):
        ligar_arquivo(cena.con, cena.u, cena.id, arquivo.id, B)


def test_arquivo_repetido_ou_do_mesmo_mes_e_recusado(cena: Cena) -> None:
    cena.enviar(balancete())
    with pytest.raises(ImportacaoInvalida, match="já foi enviado"):
        cena.enviar(balancete())
    outro = balancete(receita="9.00", nome="outro.xls")
    with pytest.raises(ImportacaoInvalida, match=r"10/2026 desta empresa \(b.xls\)"):
        cena.enviar(outro)
    antigo = obter_importacao(cena.con, cena.u, cena.id).arquivos[0]
    remover_arquivo(cena.con, cena.u, cena.id, antigo.id)
    cena.enviar(outro)
    assert cena.empresa().meses[0].receita == Decimal("9.00")


def test_desfazer_tira_da_carteira_preserva_o_original_e_deixa_refazer(cena: Cena) -> None:
    ja = criar_cliente(cena.con, cena.u, nome="Já Cliente", cnpj=B, regime=None)
    cena.enviar(balancete())
    cena.enviar(balancete(cnpj=B))
    cena.adicionar()
    novo = cena.empresa(A).cliente_id
    assert novo is not None
    desfazer(cena.con, cena.u, cena.id)
    assert [c.id for c in listar_clientes(cena.con, cena.u)] == [ja]
    assert obter_cliente(cena.con, cena.u, novo) is None
    assert numeros_do_cliente(cena.con, cena.u, ja) == []
    with abrir_sessao(cena.con, cena.u.escritorio_id):
        assert cena.con.execute("SELECT count(*) FROM documento").fetchone() == (2,)
    aberta = importacao_aberta(cena.con, cena.u)
    assert aberta is not None and aberta.id == cena.id
    cena.adicionar()  # corrigido, entra de novo na mesma pasta
    assert {c.id for c in listar_clientes(cena.con, cena.u)} == {ja, novo}
    assert len(listar_documentos(cena.con, cena.u, novo)) == 1


def test_desfazer_nao_apaga_trabalho_novo(cena: Cena) -> None:
    cena.enviar(balancete())
    cena.adicionar()
    cena.con.commit()
    cliente = cena.empresa().cliente_id
    assert cliente is not None
    enviar_documento(
        cena.con,
        cena.arm,
        cena.u,
        cliente_id=cliente,
        competencia=NOV,
        nome="n.xml",
        tipo="xml",
        conteudo=b"n",
    )
    with pytest.raises(ImportacaoInvalida, match="já há trabalho novo em Empresa Fictícia"):
        desfazer(cena.con, cena.u, cena.id)
    assert len(listar_clientes(cena.con, cena.u)) == 1


def test_desfazer_exige_nao_haver_outra_aberta(cena: Cena) -> None:
    with pytest.raises(ImportacaoInvalida, match="Não há entrada"):
        desfazer(cena.con, cena.u, cena.id)
    cena.enviar(balancete())
    cena.adicionar()
    abrir_importacao(cena.con, cena.u)
    with pytest.raises(ImportacaoInvalida, match="outra importação em andamento"):
        desfazer(cena.con, cena.u, cena.id)


def test_falha_no_meio_nao_deixa_ninguem_na_carteira(
    cena: Cena, monkeypatch: pytest.MonkeyPatch
) -> None:
    cena.enviar(balancete())
    cena.enviar(balancete(cnpj=B))
    cena.con.commit()

    def falhar(_chave: str) -> bytes:
        raise OSError("disco")

    monkeypatch.setattr(cena.arm, "ler", falhar)
    with pytest.raises(OSError, match="disco"):
        cena.adicionar()
    assert listar_clientes(cena.con, cena.u) == []
    assert obter_importacao(cena.con, cena.u, cena.id).estado == "aberta"


def test_cadastro_manual_de_quem_saiu_reativa_a_mesma_pasta(cena: Cena) -> None:
    cena.enviar(balancete())
    cena.adicionar()
    antes: UUID | None = cena.empresa().cliente_id
    desfazer(cena.con, cena.u, cena.id)
    assert criar_cliente(cena.con, cena.u, nome="De volta", cnpj=A, regime=None) == antes


def test_outro_escritorio_nao_ve_nem_muda(cena: Cena) -> None:
    cena.enviar(balancete(duvidas=BONIFICACAO))
    eid = cena.empresa().id
    intruso = _usuario(cena.con, "b@x.com")
    assert importacao_aberta(cena.con, intruso) is None
    with pytest.raises(ImportacaoNaoEncontrada):
        obter_importacao(cena.con, intruso, cena.id)
    with pytest.raises(ImportacaoNaoEncontrada):
        adicionar(cena.con, cena.arm, intruso, cena.id)
    with pytest.raises(ImportacaoNaoEncontrada):
        mudar_empresa(cena.con, intruso, cena.id, eid, escolhida=False)
    assert abrir_importacao(cena.con, intruso) != cena.id


def faturamento(meses: dict[date, str], nome: str = "FARMÁCIA EXEM") -> ArquivoParaImportar:
    receitas = {
        m.isoformat(): {"valor": v, "origem": f"fat.pdf: {m:%m/%Y}"} for m, v in meses.items()
    }
    return ArquivoParaImportar(
        nome="fat.pdf", tipo="faturamento", conteudo=repr(meses).encode(), empresa=nome, cnpj=A,
        competencia=max(meses), dados={"receitas": receitas, "avisos": ["Falta o mês 08/2026."]},
    )  # fmt: skip


def test_faturamento_completa_os_meses_e_confere_os_outros(cena: Cena) -> None:
    cena.enviar(faturamento({date(2026, 9, 1): "900.00", OUT: "1010.00", NOV: "1100.00"}))
    assert cena.empresa().nome == "FARMÁCIA EXEM" and not cena.empresa().tem_balancete
    cena.enviar(balancete())
    e = cena.empresa()
    setembro, outubro, novembro = e.meses
    assert (
        setembro.receita == Decimal("900.00") and setembro.origens["receita"] == "fat.pdf: 09/2026"
    )
    assert setembro.fecha is None and setembro.folha is None and setembro.avisos == []
    assert outubro.receita == Decimal("1000.00")  # o balancete vale mais
    assert "difere da do relatório de faturamento (diferença de R$ -10,00)" in outubro.avisos[-1]
    assert novembro.avisos == ["Falta o mês 08/2026."]
    cena.adicionar()
    (cliente,) = listar_clientes(cena.con, cena.u)
    assert [n.receita for n in numeros_do_cliente(cena.con, cena.u, cliente.id)] == [
        Decimal("900.00"),
        Decimal("1000.00"),
        Decimal("1100.00"),
    ]


def test_nome_cortado_e_completado_pelo_arquivo_seguinte(cena: Cena) -> None:
    nome = balancete().empresa
    cena.enviar(faturamento({OUT: "1000.00"}, nome=nome[:6]))
    assert cena.empresa().nome == nome[:6]
    cena.enviar(balancete())
    assert cena.empresa().nome == nome


# Arquivo enviado na página do cliente


def _na_pagina(cena: Cena, cliente: UUID, a: ArquivoParaImportar) -> None:
    doc = enviar_documento(
        cena.con, cena.arm, cena.u, cliente_id=cliente, competencia=a.competencia, nome=a.nome,
        tipo=a.tipo, conteudo=a.conteudo,
    )  # fmt: skip
    ler_na_pagina_do_cliente(cena.con, cena.u, cliente, doc.id, a)


def test_arquivo_da_pagina_do_cliente_vira_numero_e_soma_com_o_importado(cena: Cena) -> None:
    cena.enviar(balancete())
    cena.adicionar()
    (cliente,) = listar_clientes(cena.con, cena.u)
    _na_pagina(cena, cliente.id, pgdas(folha="321.00"))
    (mes,) = numeros_do_cliente(cena.con, cena.u, cliente.id)
    # A folha vem do extrato novo; as compras continuam as do balancete importado.
    assert mes.folha == Decimal("321.00") and mes.compras is not None and mes.detalhes["das"]
    _na_pagina(cena, cliente.id, replace(pgdas(folha="400.00"), conteudo=b"outro"))
    (mes,) = numeros_do_cliente(cena.con, cena.u, cliente.id)
    assert mes.folha == Decimal("400.00")  # o arquivo mais novo do mesmo tipo e mês


def test_arquivo_de_outra_empresa_nao_vira_numero(cena: Cena) -> None:
    cliente = criar_cliente(cena.con, cena.u, nome="B", cnpj=B, regime="simples")
    with pytest.raises(ImportacaoInvalida, match="CNPJ do arquivo"):
        _na_pagina(cena, cliente, pgdas())
    assert numeros_do_cliente(cena.con, cena.u, cliente) == []
