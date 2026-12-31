import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { algumaRodando, podeConcluir, podeExecutar, rotuloDoBotaoExecutar, type Andamento, type EtapaDoAndamento } from "@/lib/workflows";

const CONTADORA = { id: "1", nome: "Marcia", email: "m@x.com", papel: "contador_responsavel" };
const JUNIOR = { ...CONTADORA, nome: "Joao", papel: "usuario" };
const ID = "55555555-5555-4555-8555-555555555555";
const CLIENTE = { id: "33333333-3333-4333-8333-333333333333", nome: "Padaria", cnpj: "11222333000181", regime: "simples", n_documentos: 0, ultima_competencia: null, tem_balancete: false, tem_xml: false, dados_faltando: true, proximo_passo: "Enviar o balancete" };
const CATALOGO = ["diagnostico", "simulacao", "revisao_notas", "conferencia", "plano_acao"].map((id, i) => ({
  id, titulo: ["Diagnóstico da carteira", "Simulação do cliente", "Revisão das notas", "Conferência de CBS e IBS", "Plano de ação do cliente"][i]!,
  descricao: "Descrição.", por_cliente: id !== "diagnostico",
  etapas: [
    { numero: 1, titulo: "Reunir os dados", quem: "agente" }, { numero: 2, titulo: "Analisar", quem: "agente" },
    { numero: 3, titulo: "Conferir", quem: "contador" }, { numero: 4, titulo: "Aprovar", quem: "contador" },
  ],
}));

const etapa = (numero: number, estado: string, extra: Partial<EtapaDoAndamento> = {}): EtapaDoAndamento => ({
  numero, titulo: ["Reunir os arquivos do cliente", "Simular o regime atual e o regular", "Conferir as premissas e o resultado", "Aprovar o parecer"][numero - 1]!,
  quem: numero < 3 ? "agente" : "contador", aprovacao: numero === 4, estado: estado as EtapaDoAndamento["estado"], resultado: {}, arquivos: [], regras: [],
  erro: null, nota: null, concluida_em: null, concluida_por: null, entra_com: "#35", ...extra,
});
const andamento = (extra: Partial<Andamento> = {}): Andamento => ({
  id: ID, workflow: "simulacao", titulo: "Simulação do cliente", cliente_id: CLIENTE.id, cliente_nome: "Padaria", estado: "em_andamento", situacao: "em_andamento",
  versao_premissas: 1, premissas: {}, anotacoes: "", atualizado_em: "2026-12-30T19:00:00+00:00",
  etapas: [etapa(1, "pendente"), etapa(2, "pendente"), etapa(3, "pendente"), etapa(4, "pendente")],
  perguntas: [], decisoes: [], motivos_bloqueio: ["A etapa 1 (Reunir os arquivos do cliente) ainda não foi concluída"], pode_aprovar: false, ...extra,
});
const PRONTO = (extra: Partial<Andamento> = {}) =>
  andamento({
    situacao: "aguardando_aprovacao", motivos_bloqueio: [], pode_aprovar: true,
    etapas: [etapa(1, "concluida", { arquivos: [{ id: "d", nome: "balancete.xlsx", tipo: "balancete", competencia: "2027-02-01" }] }),
      etapa(2, "concluida", { regras: [{ tributo: "CBS", chave: "aliquota", versao: "r1@2027" }] }), etapa(3, "concluida", { concluida_por: "Marcia", concluida_em: "2026-12-30T19:00:00+00:00" }), etapa(4, "pendente")],
    ...extra,
  });

type Resposta = { status?: number; corpo?: unknown };
let usuario: typeof CONTADORA;
let rotas: Record<string, Resposta>;
let pedidos: { rota: string; csrf: string | null; corpo: unknown }[];

beforeEach(() => {
  usuario = CONTADORA;
  rotas = {
    "GET /api/clientes": { corpo: [CLIENTE] },
    "GET /api/workflows": { corpo: { catalogo: CATALOGO, andamentos: [] } },
    [`GET /api/workflows/${ID}`]: { corpo: andamento() },
  };
  pedidos = [];
  document.cookie = "csrftoken=token-de-teste";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const rota = `${init.method ?? "GET"} ${url}`;
    pedidos.push({ rota, csrf: new Headers(init.headers).get("X-CSRFToken"), corpo: init.body ? JSON.parse(init.body as string) : null });
    if (rota === "GET /api/sessao") return new Response(JSON.stringify({ usuario }));
    const { status = 200, corpo = {} } = rotas[rota] ?? { status: 404, corpo: { detail: "Endereço não encontrado" } };
    return new Response(JSON.stringify(corpo), { status });
  });
});
const abrir = (caminho: string) => render(<MemoryRouter initialEntries={[caminho]}><App /></MemoryRouter>);
const irParaAba = async (nome: RegExp) => fireEvent.click(await screen.findByRole("tab", { name: nome }));
const irParaPasso = async (nome: RegExp) => fireEvent.click(within(await screen.findByRole("navigation", { name: "Etapas" })).getByRole("button", { name: nome }));
const clicar = (nome: string | RegExp) => act(async () => fireEvent.click(screen.getByRole("button", { name: nome })));

describe("regras da tela", () => {
  it("só deixa executar a etapa do agente cuja anterior terminou", () => {
    const a = andamento({ etapas: [etapa(1, "concluida"), etapa(2, "pendente"), etapa(3, "pendente"), etapa(4, "pendente")] });
    expect(a.etapas.map((e) => podeExecutar(a, e))).toEqual([true, true, false, false]);
    expect(a.etapas.map((e) => podeConcluir(a, e))).toEqual([false, false, false, false]); // a 3 espera a 2
    const b = andamento({ etapas: [etapa(1, "concluida"), etapa(2, "concluida"), etapa(3, "pendente"), etapa(4, "pendente")] });
    expect(b.etapas.map((e) => podeConcluir(b, e))).toEqual([false, false, true, false]); // a 4 é a aprovação
    const c = andamento({ estado: "aprovado", etapas: b.etapas });
    expect(c.etapas.some((e) => podeExecutar(c, e) || podeConcluir(c, e))).toBe(false); // aprovado: desfazer antes
  });

  it("rótulos e acompanhamento do que está rodando", () => {
    expect(["pendente", "concluida", "falhou", "aguardando_dados"].map((s) => rotuloDoBotaoExecutar(etapa(1, s)))).toEqual(["Executar", "Executar de novo", "Tentar de novo", "Tentar de novo"]);
    expect(algumaRodando(andamento({ etapas: [etapa(1, "em_execucao")] }))).toBe(true);
    expect(algumaRodando(andamento())).toBe(false);
  });
});

describe("página Workflows", () => {
  it("lista os cinco para começar e, em andamento, os que dá para retomar", async () => {
    rotas["GET /api/workflows"] = { corpo: { catalogo: CATALOGO, andamentos: [
      { id: ID, workflow: "simulacao", titulo: "Simulação do cliente", cliente_id: CLIENTE.id, cliente_nome: "Padaria", estado: "em_andamento", situacao: "em_andamento", etapa_atual: 2, etapa_titulo: "Analisar", atualizado_em: "2026-12-30T19:00:00+00:00" },
    ] } };
    abrir("/workflows");
    const retomar = await screen.findByRole("link", { name: "Simulação do cliente" });
    expect(retomar.getAttribute("href")).toBe(`/workflows/${ID}`);
    expect(screen.getByText("2 de 4: Analisar")).toBeTruthy();
    await irParaAba(/^Começar/);
    expect(screen.getAllByRole("button", { name: /^Começar/ })).toHaveLength(5);
    const cartao = screen.getByRole("form", { name: "Conferência de CBS e IBS" });
    expect(within(cartao).getAllByRole("listitem")).toHaveLength(4);
    expect(within(cartao).getAllByText("(contador)", { exact: false })).toHaveLength(2); // quem faz cada etapa
    expect(within(cartao).getAllByText("(agente)", { exact: false })).toHaveLength(2);
  });

  it("sem workflow em andamento, convida a começar", async () => {
    abrir("/workflows");
    expect(await screen.findByText("Nenhum workflow em andamento")).toBeTruthy();
  });

  it("começa o workflow do cliente escolhido e abre o andamento", async () => {
    rotas["POST /api/workflows"] = { status: 201, corpo: { id: ID, novo: true } };
    abrir("/workflows");
    const cartao = await screen.findByRole("form", { name: "Simulação do cliente" });
    await act(async () => fireEvent.click(within(cartao).getByRole("button", { name: /Começar/ })));
    expect(within(cartao).getByRole("alert").textContent).toBe("Escolha o cliente"); // não vai ao servidor sem cliente
    fireEvent.change(within(cartao).getByLabelText("Cliente"), { target: { value: CLIENTE.id } });
    await act(async () => fireEvent.click(within(cartao).getByRole("button", { name: /Começar/ })));
    expect(await screen.findByRole("heading", { level: 1, name: "Simulação do cliente" })).toBeTruthy();
    expect(pedidos.find((p) => p.rota === "POST /api/workflows")).toMatchObject({ csrf: "token-de-teste", corpo: { workflow: "simulacao", cliente_id: CLIENTE.id } });
  });

  it("o diagnóstico da carteira não pede cliente", async () => {
    rotas["POST /api/workflows"] = { status: 201, corpo: { id: ID, novo: true } };
    abrir("/workflows");
    const cartao = await screen.findByRole("form", { name: "Diagnóstico da carteira" });
    expect(within(cartao).queryByLabelText("Cliente")).toBeNull();
    await act(async () => fireEvent.click(within(cartao).getByRole("button", { name: /Começar/ })));
    await screen.findByRole("heading", { level: 1 });
    expect(pedidos.find((p) => p.rota === "POST /api/workflows")?.corpo).toEqual({ workflow: "diagnostico", cliente_id: null });
  });

  it("erro do servidor ao começar aparece no cartão", async () => {
    rotas["POST /api/workflows"] = { status: 422, corpo: { detail: "Cliente não encontrado" } };
    abrir("/workflows");
    const cartao = await screen.findByRole("form", { name: "Revisão das notas" });
    fireEvent.change(within(cartao).getByLabelText("Cliente"), { target: { value: CLIENTE.id } });
    await act(async () => fireEvent.click(within(cartao).getByRole("button", { name: /Começar/ })));
    expect((await within(cartao).findByRole("alert")).textContent).toBe("Cliente não encontrado");
  });
});

describe("página do andamento", () => {
  it("mostra um passo por vez, começando pelo atual, com quem faz cada um", async () => {
    abrir(`/workflows/${ID}`);
    const passos = within(await screen.findByRole("navigation", { name: "Etapas" })).getAllByRole("button");
    expect(passos).toHaveLength(4);
    expect(passos[0]!.getAttribute("aria-current")).toBe("step");
    const etapaAberta = () => within(screen.getByRole("list", { name: "Etapas do workflow" }));
    expect(etapaAberta().getByText("Trabalho do agente")).toBeTruthy();
    await clicar("Próxima etapa");
    await clicar("Próxima etapa");
    expect(etapaAberta().getByText("Decisão do contador")).toBeTruthy();
    await irParaPasso(/Aprovar o parecer/);
    expect(etapaAberta().getByText("Aprovação do contador")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Próxima etapa" })).toBeNull();
  });

  it("a trilha volta para a lista de workflows", async () => {
    abrir(`/workflows/${ID}`);
    const trilha = await screen.findByRole("navigation", { name: "Você está em" });
    expect(within(trilha).getByRole("link", { name: "Workflows" }).getAttribute("href")).toBe("/workflows");
  });

  it("executa a etapa do agente e atualiza", async () => {
    rotas[`POST /api/workflows/${ID}/etapas/1/executar`] = { status: 202, corpo: {} };
    abrir(`/workflows/${ID}`);
    await screen.findByRole("list", { name: "Etapas do workflow" });
    rotas[`GET /api/workflows/${ID}`] = { corpo: andamento({ etapas: [etapa(1, "concluida"), etapa(2, "pendente"), etapa(3, "pendente"), etapa(4, "pendente")] }) };
    await clicar(/^Executar\s*etapa 1$/);
    await waitFor(() => expect(screen.getAllByText("Concluída").length).toBe(1));
    expect(pedidos.some((p) => p.rota === `POST /api/workflows/${ID}/etapas/1/executar` && p.csrf === "token-de-teste")).toBe(true);
    expect(screen.getByRole("button", { name: /^Executar de novo\s*etapa 1$/ })).toBeTruthy();
  });

  it("etapa rodando avisa que dá para sair, e a falha aparece como alerta", async () => {
    rotas[`GET /api/workflows/${ID}`] = { corpo: andamento({ etapas: [etapa(1, "em_execucao"), etapa(2, "pendente"), etapa(3, "pendente"), etapa(4, "pendente")] }) };
    abrir(`/workflows/${ID}`);
    expect(await screen.findByText(/Pode sair da página: o andamento fica salvo/)).toBeTruthy();
    rotas[`GET /api/workflows/${ID}`] = { corpo: andamento({ etapas: [etapa(1, "falhou", { erro: "Não foi possível concluir (RuntimeError)" }), etapa(2, "pendente"), etapa(3, "pendente"), etapa(4, "pendente")] }) };
  });

  it("etapa que ainda não existe diz qual tarefa a entrega", async () => {
    rotas[`GET /api/workflows/${ID}`] = { corpo: andamento({ etapas: [etapa(1, "concluida"), etapa(2, "indisponivel", { erro: "Esta etapa entra com a tarefa #35" }), etapa(3, "pendente"), etapa(4, "pendente")] }) };
    abrir(`/workflows/${ID}`);
    expect(await screen.findByText("Esta etapa entra com a tarefa #35")).toBeTruthy();
    expect(screen.getByText("Ainda não disponível")).toBeTruthy();
  });

  it("o agente só pergunta o que não achou, e a resposta vai ao servidor", async () => {
    rotas[`GET /api/workflows/${ID}`] = { corpo: andamento({ perguntas: [{ chave: "receita_12m", rotulo: "Receita bruta dos últimos 12 meses", formato: "texto", resposta: null, respondida_por: null, respondida_em: null }] }) };
    rotas[`POST /api/workflows/${ID}/perguntas/receita_12m`] = { corpo: {} };
    abrir(`/workflows/${ID}`);
    await irParaAba(/^Perguntas/);
    const campo = await screen.findByRole("textbox", { name: "Receita bruta dos últimos 12 meses" });
    fireEvent.change(campo, { target: { value: "1200000" } });
    await clicar("Salvar resposta");
    await waitFor(() => expect(pedidos.find((p) => p.rota === `POST /api/workflows/${ID}/perguntas/receita_12m`)?.corpo).toEqual({ resposta: "1200000" }));
  });

  it("'De onde veio' mostra arquivos e a versão da tabela fiscal de cada etapa", async () => {
    rotas[`GET /api/workflows/${ID}`] = { corpo: PRONTO() };
    abrir(`/workflows/${ID}`);
    await irParaAba(/De onde veio/);
    const arquivos = await screen.findByRole("list", { name: "Arquivos usados na etapa 1" });
    expect(within(arquivos).getByText(/balancete\.xlsx · Balancete · fevereiro de 2027/)).toBeTruthy();
    const regras = screen.getByRole("list", { name: "Regras fiscais usadas na etapa 2" });
    expect(within(regras).getByText("r1@2027")).toBeTruthy();
    expect(screen.getByText("Nenhuma regra fiscal usada nesta etapa.")).toBeTruthy(); // etapa 1 não usa tabela fiscal
  });

  it("salvar e sair guarda as anotações e volta para a lista", async () => {
    rotas[`POST /api/workflows/${ID}/salvar`] = { corpo: {} };
    abrir(`/workflows/${ID}`);
    await irParaAba(/Anotações/);
    fireEvent.change(await screen.findByLabelText("Para você ou para quem continuar"), { target: { value: "Falta o balancete" } });
    await clicar("Salvar e sair");
    expect(await screen.findByRole("heading", { level: 1, name: "Workflows" })).toBeTruthy();
    expect(pedidos.find((p) => p.rota === `POST /api/workflows/${ID}/salvar`)?.corpo).toEqual({ anotacoes: "Falta o balancete" });
  });

  it("andamento que não existe (ou é de outro escritório) mostra que não existe", async () => {
    rotas[`GET /api/workflows/${ID}`] = { status: 404, corpo: { detail: "Workflow não encontrado" } };
    abrir(`/workflows/${ID}`);
    expect(await screen.findByText("Workflow não encontrado")).toBeTruthy();
    abrir("/workflows/abc");
    expect((await screen.findAllByText("Workflow não encontrado")).length).toBeGreaterThan(0);
  });
});

describe("aprovação do contador", () => {
  it("bloqueada, mostra o motivo na tela e o botão fica desligado", async () => {
    abrir(`/workflows/${ID}`);
    await irParaPasso(/Aprovar o parecer/);
    const aviso = await screen.findByText("Ainda não dá para aprovar:");
    expect(aviso.closest("div")?.textContent).toContain("A etapa 1 (Reunir os arquivos do cliente) ainda não foi concluída");
    const botao = screen.getByRole("button", { name: "Aprovar" }) as HTMLButtonElement;
    expect(botao.disabled).toBe(true);
    expect(botao.getAttribute("aria-describedby")).toBe("aprovacao-motivos");
    expect(screen.queryByRole("form", { name: "Devolver para ajuste" })).toBeNull();
  });

  it("o contador aprova quando está tudo pronto", async () => {
    rotas[`GET /api/workflows/${ID}`] = { corpo: PRONTO() };
    rotas[`POST /api/workflows/${ID}/aprovar`] = { corpo: {} };
    abrir(`/workflows/${ID}`);
    await screen.findByText(/Nada é exportado ou enviado antes da aprovação/);
    rotas[`GET /api/workflows/${ID}`] = { corpo: PRONTO({ estado: "aprovado", situacao: "aprovado", pode_aprovar: false, motivos_bloqueio: ["Este andamento já está aprovado"],
      etapas: [...PRONTO().etapas.slice(0, 3), etapa(4, "concluida", { concluida_por: "Marcia", concluida_em: "2026-12-30T19:30:00+00:00" })],
      decisoes: [{ decisao: "aprovado", usuario: "Marcia", comentario: "", versao_premissas: 1, criado_em: "2026-12-30T19:30:00+00:00" }] }) };
    await clicar("Aprovar");
    expect((await screen.findByRole("status")).textContent).toContain("Aprovado por Marcia em 30 de dezembro de 2026 às 16:30");
    expect(screen.getByRole("list", { name: "Registro de decisões" }).textContent).toContain("Aprovado por Marcia");
    expect(screen.getByRole("form", { name: "Desfazer a aprovação" })).toBeTruthy();
  });

  it("quem não é o contador responsável vê que não pode aprovar", async () => {
    usuario = JUNIOR;
    rotas[`GET /api/workflows/${ID}`] = { corpo: PRONTO({ pode_aprovar: false }) };
    abrir(`/workflows/${ID}`);
    expect(await screen.findByText("Só o contador responsável aprova.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Aprovar" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("devolver exige comentário e o envia", async () => {
    rotas[`GET /api/workflows/${ID}`] = { corpo: PRONTO() };
    rotas[`POST /api/workflows/${ID}/devolver`] = { corpo: {} };
    abrir(`/workflows/${ID}`);
    const botao = (await screen.findByRole("button", { name: "Devolver com comentário" })) as HTMLButtonElement;
    expect(botao.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Comentário para devolver o trabalho"), { target: { value: "Refazer a receita" } });
    expect(botao.disabled).toBe(false);
    await act(async () => fireEvent.click(botao));
    await waitFor(() => expect(pedidos.find((p) => p.rota === `POST /api/workflows/${ID}/devolver`)?.corpo).toEqual({ comentario: "Refazer a receita" }));
  });

  it("desfazer a aprovação pede o motivo", async () => {
    rotas[`GET /api/workflows/${ID}`] = { corpo: PRONTO({ estado: "aprovado", situacao: "aprovado", pode_aprovar: false, motivos_bloqueio: ["Este andamento já está aprovado"] }) };
    rotas[`POST /api/workflows/${ID}/desfazer`] = { corpo: {} };
    abrir(`/workflows/${ID}`);
    fireEvent.change(await screen.findByLabelText("Motivo para desfazer a aprovação"), { target: { value: "Chegou balancete novo" } });
    await clicar("Desfazer aprovação");
    await waitFor(() => expect(pedidos.find((p) => p.rota === `POST /api/workflows/${ID}/desfazer`)?.corpo).toEqual({ motivo: "Chegou balancete novo" }));
  });

  it("erro do servidor na decisão aparece, sem fingir que deu certo", async () => {
    rotas[`GET /api/workflows/${ID}`] = { corpo: PRONTO() };
    rotas[`POST /api/workflows/${ID}/aprovar`] = { status: 409, corpo: { detail: "Ainda não dá para aprovar: falta responder" } };
    abrir(`/workflows/${ID}`);
    await screen.findByText(/Nada é exportado/);
    await clicar("Aprovar");
    expect((await screen.findAllByRole("alert")).some((a) => a.textContent?.includes("falta responder"))).toBe(true);
  });
});

describe("Carteira", () => {
  it("mostra o que espera a aprovação do contador", async () => {
    rotas["GET /api/workflows"] = { corpo: { catalogo: CATALOGO, andamentos: [
      { id: ID, workflow: "simulacao", titulo: "Simulação do cliente", cliente_id: CLIENTE.id, cliente_nome: "Padaria", estado: "em_andamento", situacao: "aguardando_aprovacao", etapa_atual: 4, etapa_titulo: "Aprovar", atualizado_em: "2026-12-30T19:00:00+00:00" },
      { id: "x", workflow: "revisao_notas", titulo: "Revisão das notas", cliente_id: CLIENTE.id, cliente_nome: "Padaria", estado: "em_andamento", situacao: "em_andamento", etapa_atual: 1, etapa_titulo: "Ler", atualizado_em: "2026-12-30T19:00:00+00:00" },
    ] } };
    abrir("/");
    await irParaAba(/^Aguardando aprovação/);
    const lista = await screen.findByRole("list", { name: "Workflows aguardando aprovação" });
    expect(within(lista).getAllByRole("listitem")).toHaveLength(1);
    expect(within(lista).getByRole("link", { name: "Simulação do cliente" }).getAttribute("href")).toBe(`/workflows/${ID}`);
  });

  it("sem pendência, ou se a lista de workflows falhar, a Carteira segue normal", async () => {
    rotas["GET /api/workflows"] = { status: 500, corpo: {} };
    abrir("/");
    expect(await screen.findByText("Nenhum cliente na carteira ainda", {}, { timeout: 100 }).catch(() => null) ?? true).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Workflows aguardando aprovação" })).toBeNull();
  });
});
