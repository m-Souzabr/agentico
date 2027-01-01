import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { textoDoValor, tituloDaCarteira, type Analise, type AnaliseDaCarteira } from "@/lib/analise";
import { enderecoSeguro } from "@/lib/assistente";
import { pedidoDeDocumentos, tarefaCombina, type Tarefa } from "@/lib/tarefas";

const ID = "33333333-3333-4333-8333-333333333333";
const AND = "55555555-5555-4555-8555-555555555555";
const CLIENTE = { id: ID, nome: "Clinica", cnpj: "11222333000181", regime: "presumido", compradores: null, n_documentos: 1, ultima_competencia: null, tem_balancete: true, tem_xml: true, dados_faltando: false, sem_estimativa: false, proximo_passo: "Simular" };
const ANALISE: Analise = {
  cliente_id: ID, nome: "Clinica", regime: "presumido", compradores: null, periodo: "2027-07-01", prazo: null, situacao: "perde", motivo: "Paga mais com CBS e IBS do que hoje com PIS e Cofins",
  valor: "-5700.00", confianca: "media", projecao: { mensal: "-950.00", anual: "-11400.00", sobre_receita: "-0.0950", reajuste: "0.1118" },
  resultado: [{ rotulo: "CBS e IBS, no semestre", valor: "8100.00" }], ressalvas: ["Base: 3 meses."], memoria: [{ descricao: "Receita", formula: "1 x 6", valor: "6" }],
  motivos: [{ tipo: "preco", texto: "Um reajuste de 11,18% no preço anularia a perda estimada" }],
};
const SEM: Analise = { ...ANALISE, cliente_id: "b", nome: "Loja", situacao: "sem_estimativa", motivo: "Falta o balancete", valor: null, confianca: null, projecao: null, resultado: [], motivos: [{ tipo: "dados", texto: "Falta o balancete" }] };
const CARTEIRA: AnaliseDaCarteira = { periodo: "2027-07-01", prazo_da_opcao: null, clientes: [ANALISE, SEM], totais: { atencao: 0, impacto: 0, preco: 1, regime: 0, revisao: 0, dados: 1 } };
const TAREFA: Tarefa = { id: "t1", cliente_id: ID, cliente_nome: "Clinica", tipo: "documento", titulo: "Pedir o balancete", detalhe: "", prazo: "2027-07-01", estado: "aberta", atrasada: true, automatica: true, encerrada_em: null, encerrada_por: null };

let rotas: Record<string, { status?: number; corpo?: unknown }>;
let pedidos: { rota: string; corpo: unknown }[];
beforeEach(() => {
  rotas = {
    "GET /api/sessao": { corpo: { usuario: { id: "1", nome: "Ana", email: "a@x.com", papel: "contador_responsavel" } } },
    "GET /api/clientes": { corpo: [CLIENTE] },
    [`GET /api/clientes/${ID}`]: { corpo: CLIENTE },
    [`GET /api/clientes/${ID}/documentos`]: { corpo: [] },
    [`GET /api/clientes/${ID}/analise`]: { corpo: ANALISE },
    [`GET /api/clientes/${ID}/orientacoes`]: { corpo: [] },
    [`GET /api/tarefas?cliente_id=${ID}`]: { corpo: [TAREFA] },
    "GET /api/tarefas": { corpo: [TAREFA, { ...TAREFA, id: "t2", titulo: "Ligar", tipo: "outra", atrasada: false, estado: "concluida" }] },
    "GET /api/carteira/analise": { corpo: CARTEIRA },
    "GET /api/workflows": { corpo: { catalogo: [], andamentos: [] } },
  };
  pedidos = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const rota = `${init.method ?? "GET"} ${url}`;
    pedidos.push({ rota, corpo: init.body ? JSON.parse(init.body as string) : null });
    const { status = 200, corpo = {} } = rotas[rota] ?? { status: 404, corpo: { detail: "Endereço não encontrado" } };
    return new Response(JSON.stringify(corpo), { status });
  });
});
const abrir = (caminho: string) => render(<MemoryRouter initialEntries={[caminho]}><App /></MemoryRouter>);
const clicar = (nome: string | RegExp) => act(async () => fireEvent.click(screen.getByRole("button", { name: nome })));
const enviado = (rota: string) => pedidos.find((p) => p.rota === rota)?.corpo;

describe("regras da tela", () => {
  it("textos do valor e do título da Carteira", () => {
    expect(textoDoValor(ANALISE)).toBe("−R$ 5.700");
    expect(textoDoValor(SEM)).toBe("Sem estimativa");
    expect(textoDoValor({ valor: "0.00", situacao: "sem_mudanca" })).toBe("Sem mudança");
    expect(tituloDaCarteira(CARTEIRA)).toBe("A reforma muda a conta de 1 cliente");
    expect(tituloDaCarteira({ ...CARTEIRA, totais: { ...CARTEIRA.totais, atencao: 2 } })).toBe("2 clientes pedem atenção agora");
    expect(tituloDaCarteira({ ...CARTEIRA, clientes: [SEM] })).toBeNull();
  });

  it("filtro de tarefas, pedido de documentos e link seguro", () => {
    expect(tarefaCombina(TAREFA, "atrasadas") && tarefaCombina(TAREFA, "documento")).toBe(true);
    expect(tarefaCombina({ ...TAREFA, estado: "concluida" }, "abertas")).toBe(false);
    expect(pedidoDeDocumentos("Clinica", [TAREFA])).toContain("- balancete");
    expect(pedidoDeDocumentos("Clinica", [{ ...TAREFA, estado: "concluida" }])).toBeNull();
    expect(enderecoSeguro("javascript:alert(1)")).toBeUndefined();
  });
});

describe("Carteira", () => {
  it("mostra o efeito, o motivo e filtra", async () => {
    abrir("/");
    const tabela = await screen.findByRole("table", { name: "Clientes por prioridade" });
    expect(within(tabela).getByRole("img", { name: "−R$ 5.700 no semestre" })).toBeTruthy();
    expect(within(tabela).getAllByRole("rowheader").map((c) => c.textContent)).toEqual(["Clinica", "Loja"]);
    await clicar("Faltam dados (1)");
    expect(within(screen.getByRole("table", { name: "Clientes por prioridade" })).getAllByRole("rowheader").map((c) => c.textContent)).toEqual(["Loja"]);
  });

  it("sem a análise, segue com a lista simples e avisa", async () => {
    rotas["GET /api/carteira/analise"] = { status: 500 };
    abrir("/");
    expect(await screen.findByText(/Não foi possível calcular a análise/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Clinica" })).toBeTruthy();
  });
});

describe("Tarefas", () => {
  it("lista as abertas, conclui e cria", async () => {
    rotas["POST /api/tarefas/t1"] = {};
    rotas["POST /api/tarefas"] = { status: 201 };
    abrir("/tarefas");
    expect(await screen.findByRole("heading", { level: 1, name: "1 tarefa atrasada" })).toBeTruthy();
    expect(screen.queryByText("Ligar")).toBeNull();
    await clicar("Concluir Pedir o balancete");
    expect(enviado("POST /api/tarefas/t1")).toEqual({ estado: "concluida" });
    await clicar("Encerradas");
    expect(screen.getByRole("button", { name: "Reabrir Ligar" })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Nova tarefa" }));
    fireEvent.change(screen.getByLabelText("O que fazer"), { target: { value: " Revisar contrato " } });
    fireEvent.change(screen.getByLabelText("Cliente (opcional)"), { target: { value: ID } });
    await clicar("Criar tarefa");
    expect(enviado("POST /api/tarefas")).toEqual({ titulo: "Revisar contrato", detalhe: "", prazo: null, cliente_id: ID });
  });
});

describe("Cliente", () => {
  it("mostra o impacto e salva o perfil", async () => {
    rotas[`POST /api/clientes/${ID}/perfil`] = { corpo: CLIENTE };
    abrir(`/clientes/${ID}`);
    expect(await screen.findByText("R$ 8.100")).toBeTruthy();
    expect(screen.getByText("−R$ 11.400")).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/^Quem compra/), { target: { value: "empresas" } });
    await clicar("Salvar perfil");
    expect(enviado(`POST /api/clientes/${ID}/perfil`)).toEqual({ regime: "presumido", compradores: "empresas" });
    expect(await screen.findByText("Salvo")).toBeTruthy();
  });

  it("aba Tarefas traz o pedido pronto e abre o checklist; Orientações registra", async () => {
    rotas[`POST /api/clientes/${ID}/checklist`] = { status: 201 };
    rotas[`POST /api/clientes/${ID}/orientacoes`] = { status: 201 };
    abrir(`/clientes/${ID}?aba=tarefas`);
    expect((await screen.findByLabelText("Pedido de documentos")).textContent).toContain("- balancete");
    await clicar("Abrir o checklist de adequação");
    expect(pedidos.some((p) => p.rota === `POST /api/clientes/${ID}/checklist`)).toBe(true);
    fireEvent.click(screen.getByRole("tab", { name: "Orientações" }));
    fireEvent.change(screen.getByLabelText(/^O que foi orientado/), { target: { value: "Rever o preço" } });
    await clicar("Registrar");
    expect(enviado(`POST /api/clientes/${ID}/orientacoes`)).toEqual({ texto: "Rever o preço" });
  });
});

const andamento = (workflow: string, resultado: unknown, extra = {}) => ({
  id: AND, workflow, titulo: "W", cliente_id: ID, cliente_nome: "Clinica", estado: "em_andamento", situacao: "em_andamento", versao_premissas: 1, premissas: {}, anotacoes: "", atualizado_em: "2027-07-10T12:00:00Z",
  etapas: ["agente", "agente", "contador", "contador"].map((quem, i) => ({ numero: i + 1, titulo: `E${i + 1}`, quem, aprovacao: i === 3, estado: i < 2 ? "concluida" : "pendente", resultado: i === 1 ? resultado : {}, arquivos: [], regras: [], erro: null, nota: null, concluida_em: i < 2 ? "2027-07-10T12:00:00Z" : null, concluida_por: null, entra_com: "" })),
  perguntas: [], decisoes: [], motivos_bloqueio: ["falta"], pode_aprovar: false, ...extra,
});

describe("Workflow: resultado e decisões", () => {
  it("simulação mostra os números", async () => {
    rotas[`GET /api/workflows/${AND}`] = { corpo: andamento("simulacao", { analise: ANALISE, relatorio_md: "" }) };
    abrir(`/workflows/${AND}`);
    expect(await screen.findByText("R$ 8.100")).toBeTruthy();
  });

  it("revisão das notas guarda só o que o contador tirou", async () => {
    const erro = { id: "n1:1", nota: "10", emissao: "2027-01-01", item: 1, codigo: "P", descricao: "Pão", cst: "000", c_class_trib: null, ncm: null, propria: true, problemas: ["Falta o cClassTrib"] };
    rotas[`GET /api/workflows/${AND}`] = { corpo: andamento("revisao_notas", { notas: 1, itens: 2, com_problema: 2, erros: [erro, { ...erro, id: "n1:2", item: 2 }], fonte: "tabela" }) };
    rotas[`POST /api/workflows/${AND}/salvar`] = {};
    abrir(`/workflows/${AND}`);
    fireEvent.click(await screen.findByRole("checkbox", { name: /item 2/ }));
    await clicar("Salvar decisões");
    expect(enviado(`POST /api/workflows/${AND}/salvar`)).toEqual({ premissas: { "item:n1:2": "manter" } });
  });

  it("plano de ação guarda o comunicado editado e, aprovado, trava", async () => {
    const plano = { tarefas: [{ id: "x", titulo: "Rever preço", prazo: null }], comunicado: "Olá" };
    rotas[`GET /api/workflows/${AND}`] = { corpo: andamento("plano_acao", plano) };
    rotas[`POST /api/workflows/${AND}/salvar`] = {};
    const { unmount } = abrir(`/workflows/${AND}`);
    fireEvent.change(await screen.findByLabelText(/^Comunicado ao cliente/), { target: { value: "Olá, tudo bem?" } });
    await clicar("Salvar decisões");
    expect(enviado(`POST /api/workflows/${AND}/salvar`)).toEqual({ premissas: { comunicado: "Olá, tudo bem?" } });
    unmount();
    const a = andamento("plano_acao", plano, { estado: "aprovado", situacao: "aprovado", premissas: { "tarefa:x": "manter" } });
    rotas[`GET /api/workflows/${AND}`] = { corpo: a };
    abrir(`/workflows/${AND}`);
    const caixa = (await screen.findByRole("checkbox")) as HTMLInputElement;
    expect([caixa.checked, caixa.disabled]).toEqual([false, true]);
    expect(screen.queryByRole("button", { name: "Salvar decisões" })).toBeNull();
  });
});

describe("Assistente", () => {
  const PERGUNTA = { id: "p1", cliente_id: ID, cliente_nome: "Clinica", estado: "concluida", criado_em: "2027-07-10T12:00:00Z", pergunta: "Muda algo?", erro: null };

  it("sem configurar, avisa e não deixa perguntar", async () => {
    rotas["GET /api/assistente"] = { corpo: { indisponivel: "O assistente ainda não foi ligado", normas: 0, perguntas: [] } };
    abrir("/assistente");
    expect(await screen.findByText(/ainda não foi ligado/)).toBeTruthy();
    expect(screen.getByText(/base de leis está vazia/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Perguntar" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("pergunta sobre um cliente, mostra a resposta com fonte e registra a orientação", async () => {
    rotas["GET /api/assistente"] = { corpo: { indisponivel: null, normas: 1, perguntas: [PERGUNTA] } };
    rotas["POST /api/assistente"] = { status: 202, corpo: { id: "p1" } };
    rotas["GET /api/assistente/p1"] = { corpo: { ...PERGUNTA, resposta: { resposta: "Muda.", exemplo: "Um exemplo", alertas: ["Depende do contrato"], sem_fonte: false, fundamentacao: [{ citacao: "TESTE 10/2025, Art. 9º", explicacao: "Trata disso", texto: "Texto", fonte_url: "https://exemplo.gov.br" }] } } };
    rotas[`POST /api/clientes/${ID}/orientacoes`] = { status: 201 };
    abrir(`/assistente?cliente=${ID}`);
    await screen.findByRole("option", { name: "Clinica" });
    fireEvent.change(screen.getByLabelText("Sua pergunta"), { target: { value: "Muda algo?" } });
    await clicar("Perguntar");
    expect(enviado("POST /api/assistente")).toEqual({ pergunta: "Muda algo?", cliente_id: ID });
    expect(await screen.findByRole("heading", { name: "TESTE 10/2025, Art. 9º" })).toBeTruthy();
    expect(screen.getByText("Depende do contrato")).toBeTruthy();
    fireEvent.click(screen.getByText(/^Registrar como orientação/));
    await clicar("Registrar");
    expect(enviado(`POST /api/clientes/${ID}/orientacoes`)).toEqual({ texto: "Muda.", origem: "assistente" });
    expect(await screen.findByText(/Orientação registrada/)).toBeTruthy();
  });

  it("resposta sem fonte vem com aviso", async () => {
    rotas["GET /api/assistente"] = { corpo: { indisponivel: null, normas: 1, perguntas: [PERGUNTA] } };
    rotas["GET /api/assistente/p1"] = { corpo: { ...PERGUNTA, resposta: { resposta: "Talvez.", exemplo: null, alertas: [], sem_fonte: true, fundamentacao: [] } } };
    abrir("/assistente?pergunta=p1");
    expect(await screen.findByText("Sem fundamentação conferida.")).toBeTruthy();
  });
});

describe("Notícias e parecer", () => {
  it("mostra a leitura do app à parte e busca os clientes ao abrir", async () => {
    rotas["GET /api/noticias"] = { corpo: { noticias: [{ id: "n1", titulo: "Prazo do Simples", link: "https://x", resumo: "", publicada_em: "2027-07-08T12:00:00Z", assunto: null, fonte: "Receita Federal", temas: [{ nome: "Simples Nacional", providencia: "Conferir a opção" }] }], leitura: { ultima_leitura: null, origem: null, com_falha: false }, licenca: { nome: "CC", url: "https://x" } } };
    rotas["GET /api/noticias/n1/clientes"] = { corpo: [{ id: ID, nome: "Clinica", motivos: ["É do Simples Nacional"] }] };
    abrir("/noticias");
    const resumo = await screen.findByText(/^O que fazer e quem pode ser afetado/);
    expect(within(screen.getByRole("article")).queryByText(/O que fazer/)).toBeNull(); // fora do texto da Receita
    expect(pedidos.some((p) => p.rota.includes("/clientes") && p.rota.includes("n1"))).toBe(false);
    const caixa = resumo.closest("details")!;
    caixa.open = true;
    await act(async () => fireEvent(caixa, new Event("toggle")));
    expect(await screen.findByRole("link", { name: "Clinica" })).toBeTruthy();
  });

  it("parecer mostra as seções extras, abre a versão do cliente e refaz a simulação", async () => {
    const md = "# T\n\n## Conclusão\n\nPaga mais.\n\n## Resultado\n\n- Hoje: R$ 1.000,00\n- Depois: R$ 2.000,00\n\n## Recomendações\n\n- Rever o preço\n\n## Gráfico: Por mês\n\n- Tipo: colunas\n- Jan: R$ 10,00\n";
    rotas["GET /api/pareceres/p9"] = { corpo: { id: "p9", cliente_id: ID, cliente_nome: "Clinica", titulo: "Impacto", competencia: null, validade: null, vencido: false, estado: "aprovado", aprovado_em: null, versao: 1, conteudo_md: md, fontes: [], regras: [], aprovador: "Ana", versoes: [] } };
    rotas["POST /api/workflows"] = { status: 201, corpo: { id: AND } };
    abrir("/pareceres/p9");
    expect(await screen.findByRole("heading", { name: "Recomendações" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Por mês" })).toBeTruthy();
    expect(screen.queryByText("Tipo: colunas")).toBeNull();
    expect(screen.getByRole("link", { name: "Abrir versão do cliente" }).getAttribute("href")).toBe("/api/pareceres/p9/cliente");
    await clicar("Refazer simulação");
    expect(enviado("POST /api/workflows")).toEqual({ workflow: "simulacao", cliente_id: ID });
  });
});
