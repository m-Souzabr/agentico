"""Escritório com clientes, meses, notas e regras para os testes de análise. Tudo FICTÍCIO."""

import json
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from banco import abrir_sessao
from banco.autenticacao import Papel, Usuario
from banco.regras import cadastrar_regra, revisar_regra

from tests.conftest import Ambiente

CNPJS = {
    "Serra": "11222333000181", "Padaria": "55666777000181", "Clinica": "99888777000100",
    "Loja": "12ABC34501DE35",
}  # fmt: skip
HOJE = date(2027, 7, 10)


class Cena:
    def __init__(self, amb: Ambiente) -> None:
        self.amb = amb
        amb.config.executar_em_segundo_plano = lambda tarefa: tarefa()
        amb.config.hoje = lambda: HOJE
        self.esc = amb.escritorio("A")
        amb.usuario(self.esc, "joao@x.com", Papel.USUARIO)
        amb.usuario(self.esc, "marcia@x.com", Papel.CONTADOR_RESPONSAVEL)
        self.joao, self.marcia = amb.entrar("joao@x.com"), amb.entrar("marcia@x.com")
        self.ids: dict[str, str] = {}

    def cliente(self, nome: str, regime: str | None) -> str:
        r = self.post("/clientes", {"nome": nome, "cnpj": CNPJS[nome], "regime": regime}, status=201)
        self.ids[nome] = r["id"]
        return self.ids[nome]

    def sql(self, texto: str, *valores: Any) -> Any:
        with self.amb.banco() as con:
            con.execute("SET ROLE agentico_app")
            with abrir_sessao(con, self.esc):
                linha = con.execute(texto, valores).fetchone()
            con.commit()
        return linha[0] if linha else None

    def meses(
        self, nome: str, n: int = 12, receita: str = "1000", compras: str | None = "600", das: bool = False
    ) -> None:
        detalhes: dict[str, Any] = {"aproximados": [], "fecha": True, "avisos": []}
        if das:
            detalhes["das"] = {"receita": receita, "debitos": {"PIS": "5", "COFINS": "15", "ICMS": "30"}}
        for k in range(n):
            self.sql(
                "INSERT INTO cliente_mes (escritorio_id, cliente_id, competencia, receita, compras, detalhes)"
                " VALUES (%s, %s, %s, %s, %s, %s) RETURNING cliente_id",
                self.esc, self.ids[nome], date(2026, 12 - k, 1), receita, compras, json.dumps(detalhes),
            )  # fmt: skip
        self.documento(nome, "balancete")

    def documento(self, nome: str, tipo: str) -> uuid.UUID:
        doc: uuid.UUID = self.sql(
            "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho, competencia, hash_sha256,"
            " tamanho_bytes) VALUES (%s, %s, %s, %s, 'k', '2026-12-01', %s, 1) RETURNING id",
            self.esc, self.ids[nome], f"{tipo}.arq", tipo, uuid.uuid4().hex * 2,
        )  # fmt: skip
        return doc

    def nota(
        self, nome: str, total: str, destinatario: str | None, numero: int, classe: str = "000001"
    ) -> None:
        nota = self.sql(
            "INSERT INTO nota_fiscal (escritorio_id, cliente_id, documento_id, chave, modelo, serie, numero,"
            " emissao, saida, emitente, destinatario, situacao, total_nota, importado_por) SELECT %s, %s, %s,"
            " %s, '55', '1', %s, '2026-12-10', true, %s, %s, 'autorizada', %s, id FROM usuario"
            " WHERE email = 'joao@x.com' RETURNING id",
            self.esc, self.ids[nome], self.documento(nome, "xml"), f"{numero:044d}", str(numero),
            CNPJS[nome], destinatario, total,
        )  # fmt: skip
        self.sql(
            "INSERT INTO nota_item (nota_id, escritorio_id, cliente_id, numero, codigo, descricao, ncm,"
            " cst_ibs_cbs, c_class_trib, valor)"
            " VALUES (%s, %s, %s, 1, %s, 'Produto', '19059090', '000', %s, %s) RETURNING numero",
            nota, self.esc, self.ids[nome], f"P{numero}", classe, total,
        )  # fmt: skip

    def regra(
        self, tributo: str, chave: str, valor: str, ini: date, fim: date | None = None, revisar: bool = True
    ) -> None:
        with self.amb.banco() as con:
            con.execute("SET ROLE agentico_app")
            with abrir_sessao(con, self.esc):
                linha = con.execute("SELECT id FROM usuario WHERE email = 'marcia@x.com'").fetchone()
            assert linha
            u = Usuario(linha[0], self.esc, "marcia@x.com", "Marcia", Papel.CONTADOR_RESPONSAVEL)
            rid = cadastrar_regra(
                con, u, tributo=tributo, chave=chave, valor=Decimal(valor), unidade="percentual",
                norma="Norma fictícia", descricao="d", vigencia_inicio=ini, vigencia_fim=fim,
            )  # fmt: skip
            if revisar:
                revisar_regra(con, u, rid)
            con.commit()

    def regras(self) -> None:
        self.regra("CBS", "aliquota", "10", date(2027, 1, 1))
        self.regra("IBS", "aliquota", "5", date(2027, 1, 1))
        self.regra("PIS", "presumido.aliquota", "1", date(2020, 1, 1), date(2026, 12, 31))
        self.regra("COFINS", "presumido.aliquota", "3", date(2020, 1, 1), date(2026, 12, 31))
        self.regra("SIMPLES", "opcao_regular.janela", "1", date(2027, 9, 1), date(2027, 9, 30))

    def post(
        self, caminho: str, corpo: Any = None, quem: dict[str, str] | None = None, status: int = 200
    ) -> dict[str, Any]:
        r = self.amb.http.post(caminho, json=corpo or {}, headers=quem or self.joao)
        assert r.status_code == status, r.text
        return dict(r.json())

    def get(self, caminho: str, quem: dict[str, str] | None = None, status: int = 200) -> Any:
        r = self.amb.http.get(caminho, headers=quem or self.joao)
        assert r.status_code == status, r.text
        return r.json()

    def ate_a_aprovacao(self, workflow: str, nome: str, **respostas: str) -> dict[str, Any]:
        """Começa, responde, roda as duas etapas do agente e marca a conferência."""
        a = self.post("/workflows", {"workflow": workflow, "cliente_id": self.ids[nome]}, status=201)["id"]
        for chave, resposta in respostas.items():
            self.post(f"/workflows/{a}/perguntas/{chave}", {"resposta": resposta})
        for etapa in (1, 2):
            d = self.post(f"/workflows/{a}/etapas/{etapa}/executar", status=202)
            assert d["etapas"][etapa - 1]["estado"] == "concluida", d["etapas"][etapa - 1]
        return self.post(f"/workflows/{a}/etapas/3/concluir", quem=self.marcia)
