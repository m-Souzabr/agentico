import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { mover, naOrdem, numerosLegiveis, ordemDe, prazoPorExtenso, tituloDasPerguntas, valorComSinal, type Impacto, type Prioridades } from "@/lib/diagnostico";
import type { Andamento, EtapaDoAndamento } from "@/lib/workflows";

const ID = "55555555-5555-4555-8555-555555555555";
const cliente = (id: string, nome: string, valor: string | null, extra: Partial<Impacto> = {}): Impacto => ({
  cliente_id: id, nome, regime: "simples", situacao: valor === null ? "sem_estimativa" : "decidir", motivo: valor === null ? "Falta o balancete" : "Recolher fora do DAS pode valer a pena",
  valor, prazo: "2027-03-31", confianca: valor === null ? null : "media", ressalvas: valor === null ? [] : ["Base: 3 meses."], memoria: [{ descricao: "Receita", formula: "1000 x 6", valor: "6000" }], ...extra,
});
const SERRA = cliente("a", "Serra", "345.00");
const LOJA = cliente("b", "Loja", null, { regime: "real" });
const etapa = (numero: number, estado: string, resultado: Record<string, unknown> = {}): EtapaDoAndamento => ({
  numero, titulo: ["Clientes", "Completar", "Impacto", "Prioridades"][numero - 1]!, quem: numero % 2 ? "agente" : "contador", aprovacao: numero === 4,
  estado: estado as EtapaDoAndamento["estado"], resultado, arquivos: [], regras: [], erro: null, nota: null, concluida_em: null, concluida_por: null, entra_com: "",
});
const E1 = etapa(1, "concluida", { clientes: 2, regimes: { simples: 1, real: 1 } });
const E3 = etapa(3, "concluida", { periodo: "2027-07-01", prazo_da_opcao: "2027-03-31", clientes: [SERRA, LOJA] });
const andamento = (etapas: EtapaDoAndamento[], extra: Partial<Andamento> = {}): Andamento => ({
  id: ID, workflow: "diagnostico", titulo: "Diagnóstico da carteira", cliente_id: null, cliente_nome: null, estado: "em_andamento", situacao: "em_andamento",
  versao_premissas: 1, premissas: {}, anotacoes: "", atualizado_em: "2026-12-30T19:00:00+00:00", etapas, perguntas: [], decisoes: [], motivos_bloqueio: [], pode_aprovar: false, ...extra,
});

let rotas: Record<string, unknown>;
let pedidos: { rota: string; corpo: unknown }[];
beforeEach(() => {
  rotas = {};
  pedidos = [];
  document.cookie = "csrftoken=t";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const rota = `${init.method ?? "GET"} ${url}`;
    pedidos.push({ rota, corpo: init.body ? JSON.parse(init.body as string) : null });
    if (rota === "GET /api/sessao") return new Response(JSON.stringify({ usuario: { id: "1", nome: "Marcia", email: "m@x.com", papel: "contador_responsavel" } }));
    if (init.method === "POST") return new Response("{}");
    return rota in rotas ? new Response(JSON.stringify(rotas[rota])) : new Response("{}", { status: 404 });
  });
});
const abrir = (a?: Andamento) => {
  if (a) rotas[`GET /api/workflows/${ID}`] = a;
  render(<MemoryRouter initialEntries={[a ? `/workflows/${ID}` : "/"]}><App /></MemoryRouter>);
};
const clicar = (nome: string | RegExp) => act(async () => fireEvent.click(screen.getByRole("button", { name: nome })));
const posts = () => pedidos.filter((p) => p.rota.startsWith("POST")).map((p) => [p.rota.replace(`POST /api/workflows/${ID}`, ""), p.corpo]);

describe("regras do diagnóstico", () => {
  it("ordem, valores e prazos", () => {
    expect(mover(["a", "b", "c"], 1, -1)).toEqual(["b", "a", "c"]);
    expect(mover(["a", "b"], 1, 1)).toEqual(["a", "b"]);
    expect([valorComSinal("345.00"), valorComSinal("-10"), valorComSinal("0"), valorComSinal(null)]).toEqual(["+R$ 345,00", "-R$ 10,00", "R$ 0,00", "Sem estimativa"]);
    expect([prazoPorExtenso(SERRA), prazoPorExtenso({ prazo: null })]).toEqual(["31/03/2027", "Prazo da opção não cadastrado"]);
    expect(numerosLegiveis("12345.678 x (0.11000000 - 0.012345)")).toBe("12.345,68 x (0,11 - 0,012345)");
    expect([0, 1, 3].map(tituloDasPerguntas)).toEqual(["Dados completos", "Falta 1 resposta", "Faltam 3 respostas"]);
    const a = andamento([E1, etapa(2, "concluida"), E3, etapa(4, "pendente", { ordem: ["b", "a"] })]);
    expect(ordemDe(a).map((c) => c.nome)).toEqual(["Loja", "Serra"]);
    const p = { clientes: [{ cliente_id: "b" }, { cliente_id: "a" }] } as Prioridades;
    expect(naOrdem([{ id: "novo" }, { id: "a" }, { id: "b" }], p).map((c) => c.id)).toEqual(["b", "a", "novo"]);
  });
});

describe("tela do diagnóstico", () => {
  it("mostra a carteira por regime, sem digitação", async () => {
    abrir(andamento([E1, etapa(2, "concluida"), E3, etapa(4, "pendente")]));
    await screen.findByRole("button", { name: /Clientes/ });
    await clicar(/Clientes/);
    expect(screen.getByRole("heading", { name: "2 clientes na carteira" })).toBeTruthy();
    expect(within(screen.getByRole("list", { name: "Clientes por regime" })).getByText("Lucro Real")).toBeTruthy();
  });

  it("só calcula depois de respondido o que falta", async () => {
    const pergunta = { chave: "comprador:a", rotulo: "Serra: quem compra mais?", formato: "comprador" as const, resposta: null, respondida_por: null, respondida_em: null };
    abrir(andamento([E1, etapa(2, "pendente"), etapa(3, "pendente"), etapa(4, "pendente")], { perguntas: [pergunta] }));
    expect(await screen.findByRole("heading", { name: "Falta 1 resposta" })).toBeTruthy();
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Calcular o impacto" }).disabled).toBe(true);
    rotas[`GET /api/workflows/${ID}`] = andamento([E1, etapa(2, "pendente"), etapa(3, "pendente"), etapa(4, "pendente")], { perguntas: [{ ...pergunta, resposta: "empresas" }] });
    const comprador = () => screen.getByRole<HTMLSelectElement>("combobox", { name: "Serra: quem compra mais?" });
    await act(async () => fireEvent.change(comprador(), { target: { value: "empresas" } }));
    expect(await screen.findByRole("heading", { name: "Dados completos" })).toBeTruthy();
    expect(comprador().value).toBe("empresas");
    await clicar("Calcular o impacto");
    expect(posts().map((p) => p[0])).toEqual(["/perguntas/comprador:a", "/etapas/2/concluir", "/etapas/3/executar"]);
    expect(posts()[0]![1]).toEqual({ resposta: "empresas" });
  });

  it("diz quem precisa decidir e quem está sem estimativa, com a memória", async () => {
    abrir(andamento([E1, etapa(2, "concluida"), E3, etapa(4, "pendente")]));
    await screen.findByRole("button", { name: /Impacto/ });
    await clicar(/Impacto/);
    const [serra, loja] = within(screen.getByRole("list", { name: "Impacto por cliente" })).getAllByRole("listitem").filter((li) => li.className === "impacto") as [HTMLElement, HTMLElement];
    expect(within(serra).getByText("+R$ 345,00")).toBeTruthy();
    expect(within(serra).getByText("Precisa decidir")).toBeTruthy();
    expect(within(serra).getByText(/confiança média/)).toBeTruthy();
    expect(within(serra).getByText(/1\.000 x 6/)).toBeTruthy();
    expect(within(loja).getByText("Falta o balancete")).toBeTruthy();
    expect(within(loja).queryByRole("img")).toBeNull();
  });

  it("muda a ordem e aprova", async () => {
    abrir(andamento([E1, etapa(2, "concluida"), E3, etapa(4, "pendente")], { situacao: "aguardando_aprovacao", pode_aprovar: true }));
    await screen.findByRole("button", { name: /^Subir\s*Serra$/ });
    await clicar(/^Subir\s*Serra$/); // já é o primeiro
    await clicar(/^Descer\s*Serra$/);
    await clicar("Aprovar prioridades");
    expect(posts().map((p) => p[0])).toEqual(["/ordem", "/aprovar"]);
    expect(posts()[0]![1]).toEqual({ ordem: ["b", "a"] });
  });
});

describe("Carteira", () => {
  const c = (id: string, nome: string) => ({ id, nome, cnpj: null, regime: "simples", n_documentos: 0, ultima_competencia: null, tem_balancete: true, tem_xml: true, dados_faltando: false, sem_estimativa: false, proximo_passo: "Pronto" });
  it("segue a ordem aprovada e mostra o impacto", async () => {
    rotas["GET /api/clientes"] = [c("n", "Alfa"), c("b", "Loja"), c("a", "Serra")];
    rotas["GET /api/carteira/prioridades"] = { prioridades: { andamento_id: ID, aprovado_em: "2026-12-30T19:00:00+00:00", periodo: "2027-07-01", clientes: [SERRA, LOJA] } };
    abrir();
    await screen.findByText("Precisa decidir: +R$ 345,00");
    expect(within(screen.getByRole("table")).getAllByRole("rowheader").map((x) => x.textContent!.trim())).toEqual(["Serra", "Loja", "Alfa"]);
    expect(screen.getByText("Fora do último diagnóstico")).toBeTruthy();
  });
});
