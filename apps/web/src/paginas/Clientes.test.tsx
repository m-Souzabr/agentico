import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { erroDaImportacao, erroDoEnvio } from "./Cliente";
import { erroDoCadastro } from "./Clientes";

const ANA = { id: "1", nome: "Ana", email: "ana@x.com", papel: "contador_responsavel" };
const ID = "33333333-3333-4333-8333-333333333333";
const CLIENTE = {
  id: ID, nome: "Serra Fina", cnpj: "11222333000181", regime: "presumido", n_documentos: 1, ultima_competencia: "2027-03-01",
  tem_balancete: true, tem_xml: false, dados_faltando: true, proximo_passo: "Enviar os XML das notas",
};
type Resposta = { status?: number; corpo?: unknown };
let rotas: Record<string, Resposta>;
let pedidos: { rota: string; csrf: string | null; corpo: unknown }[];

beforeEach(() => {
  rotas = {
    "GET /api/sessao": { corpo: { usuario: ANA } },
    "GET /api/clientes": { corpo: [CLIENTE] },
    [`GET /api/clientes/${ID}`]: { corpo: CLIENTE },
    [`GET /api/clientes/${ID}/documentos`]: { corpo: [{ competencia: "2027-03-01", documentos: [{ id: "d1", nome: "balancete.xlsx", tipo: "balancete", tamanho_bytes: 2048 }] }] },
    "GET /api/workflows": { corpo: { catalogo: [{ id: "simulacao", titulo: "Simulação do cliente", descricao: "", por_cliente: true, etapas: [] }], andamentos: [] } },
  };
  pedidos = [];
  document.cookie = "csrftoken=token-de-teste";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const rota = `${init.method ?? "GET"} ${url}`;
    const corpo = init.body instanceof FormData ? Object.fromEntries([...init.body.keys()].map((k) => [k, true])) : init.body ? JSON.parse(init.body as string) : null;
    pedidos.push({ rota, csrf: new Headers(init.headers).get("X-CSRFToken"), corpo });
    const { status = 200, corpo: resposta = {} } = rotas[rota] ?? { status: 404, corpo: { detail: "Cliente não encontrado" } };
    return new Response(JSON.stringify(resposta), { status });
  });
});

const abrir = (caminho: string) => render(<MemoryRouter initialEntries={[caminho]}><App /></MemoryRouter>);
const irParaAba = async (nome: string) => fireEvent.click(await screen.findByRole("tab", { name: nome }));
const abrirEnvio = async () => {
  await irParaAba("Arquivos");
  fireEvent.click(within(screen.getByRole("tabpanel")).getByRole("button", { name: "Enviar arquivos" }));
};
const comTamanho = (bytes: number) => Object.defineProperty(new File(["x"], "a.xml"), "size", { value: bytes });

describe("validação dos formulários", () => {
  it("cadastro: nome, CNPJ e regime", () => {
    expect(erroDoCadastro(" ", "11.222.333/0001-81", "")).toBe("Informe o nome do cliente");
    expect(erroDoCadastro("A", "123", "")).toContain("14 posições");
    expect(erroDoCadastro("A", "11.222.333/0001-81", "mei")).toBe("Escolha um regime da lista");
    expect(erroDoCadastro("A", "11.222.333/0001-81", "simples")).toBeNull();
    expect(erroDoCadastro("A", "11.222.333/0001-81", "")).toBeNull();
  });

  it("envio de arquivo e importação em lote respeitam os limites", () => {
    expect(erroDoEnvio(null, "xml", "2027-03")).toBe("Escolha um arquivo");
    expect(erroDoEnvio(comTamanho(26 * 1024 * 1024), "xml", "2027-03")).toBe("O arquivo passa de 25 MB");
    expect(erroDoEnvio(comTamanho(5), "xml", "2027-13")).toContain("AAAA-MM");
    expect(erroDoEnvio(comTamanho(5), "x", "2027-03")).toBe("Escolha o tipo do arquivo");
    expect(erroDoEnvio(comTamanho(5), "xml", "2027-03")).toBeNull();
    expect(erroDaImportacao([])).toBe("Escolha ao menos um arquivo");
    expect(erroDaImportacao(Array.from({ length: 201 }, () => comTamanho(5)))).toContain("até 200");
    expect(erroDaImportacao([comTamanho(101 * 1024 * 1024)])).toContain("100 MB");
    expect(erroDaImportacao([comTamanho(5)])).toBeNull();
  });
});

describe("página Clientes", () => {
  it("lista os clientes, com a contagem dos que têm dados faltando", async () => {
    abrir("/clientes");
    expect(await screen.findByRole("heading", { name: "1 cliente tem dados faltando" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Serra Fina" }).getAttribute("href")).toBe(`/clientes/${ID}`);
    expect(screen.getByText("11.222.333/0001-81")).toBeTruthy();
    expect(within(screen.getByRole("table")).getByText("Lucro Presumido")).toBeTruthy();
  });

  it("cadastra e abre a pasta do novo cliente", async () => {
    rotas["POST /api/clientes"] = { status: 201, corpo: { id: ID } };
    abrir("/clientes");
    await screen.findByRole("heading", { name: "1 cliente tem dados faltando" });
    await irParaAba("Adicionar");
    fireEvent.change(screen.getByLabelText("Nome do cliente"), { target: { value: " Serra Fina " } });
    fireEvent.change(screen.getByLabelText(/^CNPJ/), { target: { value: "11.222.333/0001-81" } });
    fireEvent.change(screen.getByLabelText("Regime"), { target: { value: "simples" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Cadastrar cliente" })));
    expect(await screen.findByRole("heading", { level: 1, name: "Serra Fina" })).toBeTruthy();
    const envio = pedidos.find((p) => p.rota === "POST /api/clientes")!;
    expect(envio).toMatchObject({ csrf: "token-de-teste", corpo: { nome: "Serra Fina", cnpj: "11.222.333/0001-81", regime: "simples" } });
  });

  it("CNPJ inválido é recusado antes de ir ao servidor", async () => {
    abrir("/clientes");
    await screen.findByRole("heading", { name: "1 cliente tem dados faltando" });
    await irParaAba("Adicionar");
    fireEvent.change(screen.getByLabelText("Nome do cliente"), { target: { value: "X" } });
    fireEvent.change(screen.getByLabelText(/^CNPJ/), { target: { value: "11.222.333/0001-80" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Cadastrar cliente" })));
    expect((await screen.findByRole("alert")).textContent).toContain("dígitos verificadores");
    expect(pedidos.some((p) => p.rota === "POST /api/clientes")).toBe(false);
  });

  it("mostra o erro do servidor no cadastro", async () => {
    rotas["POST /api/clientes"] = { status: 409, corpo: { detail: "Já existe um cliente com este CNPJ" } };
    abrir("/clientes");
    await screen.findByRole("heading", { name: "1 cliente tem dados faltando" });
    await irParaAba("Adicionar");
    fireEvent.change(screen.getByLabelText("Nome do cliente"), { target: { value: "X" } });
    fireEvent.change(screen.getByLabelText(/^CNPJ/), { target: { value: "11222333000181" } });
    expect(screen.getByLabelText<HTMLInputElement>(/^CNPJ/).value).toBe("11.222.333/0001-81");
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Cadastrar cliente" })));
    expect((await screen.findByRole("alert")).textContent).toContain("Já existe um cliente");
  });

  it("a busca vai para o servidor", async () => {
    rotas["GET /api/clientes?busca=zzz"] = { corpo: [] };
    abrir("/clientes");
    await screen.findByRole("heading", { name: "1 cliente tem dados faltando" });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzz" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Buscar" })));
    expect(await screen.findByText("Nenhum cliente encontrado")).toBeTruthy();
  });
});

describe("página do cliente", () => {
  it("mostra situação e arquivos (com baixar pela API), sem aba de notas", async () => {
    abrir(`/clientes/${ID}`);
    expect(await screen.findByRole("heading", { level: 1, name: "Serra Fina" })).toBeTruthy();
    await irParaAba("Arquivos");
    const baixar = await screen.findByRole("link", { name: "balancete.xlsx" });
    expect(baixar.getAttribute("href")).toBe(`/api/clientes/${ID}/documentos/d1/arquivo`);
    expect(screen.getByText("Próximo passo").nextElementSibling?.textContent).toBe("Enviar os XML das notas");
    expect(screen.queryByRole("tab", { name: /Notas|Enviar/ })).toBeNull();
  });

  it("no resumo, lista só os workflows do cliente e começa um novo", async () => {
    const andamento = (id: string, cliente: string, titulo: string) => ({ id, workflow: "simulacao", titulo, cliente_id: cliente, cliente_nome: "x", estado: "aprovado", situacao: "aprovado", etapa_atual: 4, etapa_titulo: "Aprovar", atualizado_em: "2026-12-30T12:00:00Z" });
    rotas["GET /api/workflows"] = { corpo: { catalogo: [{ id: "simulacao", titulo: "Simulação do cliente", descricao: "", por_cliente: true, etapas: [] }], andamentos: [andamento("w1", ID, "Deste"), andamento("w2", "outro", "De outro")] } };
    rotas["POST /api/workflows"] = { status: 201, corpo: { id: "w3" } };
    abrir(`/clientes/${ID}`);
    expect((await screen.findByRole("link", { name: "Deste" })).getAttribute("href")).toBe("/workflows/w1");
    expect(screen.queryByRole("link", { name: "De outro" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Novo workflow"), { target: { value: "simulacao" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Começar" })));
    expect(pedidos.find((p) => p.rota === "POST /api/workflows")?.corpo).toEqual({ workflow: "simulacao", cliente_id: ID });
  });

  it("cliente que não existe (ou é de outro escritório) mostra que não existe", async () => {
    abrir("/clientes/44444444-4444-4444-8444-444444444444");
    expect(await screen.findByText("Cliente não encontrado")).toBeTruthy();
  });

  it("endereço que não é um id também não existe", async () => {
    abrir("/clientes/abc");
    expect(await screen.findByText("Cliente não encontrado")).toBeTruthy();
  });

  it("envia o arquivo com CSRF e atualiza a lista", async () => {
    rotas[`POST /api/clientes/${ID}/documentos`] = { status: 201, corpo: {} };
    abrir(`/clientes/${ID}`);
    await abrirEnvio();
    const formulario = screen.getByRole("form", { name: "Enviar arquivos" });
    fireEvent.change(screen.getByLabelText("Tipo de arquivo"), { target: { value: "outro" } });
    fireEvent.change(formulario.querySelector<HTMLInputElement>("input[type=file]")!, { target: { files: [new File(["x"], "razao.xlsx")] } });
    fireEvent.change(screen.getByLabelText("Mês de referência"), { target: { value: "2027-03" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Enviar" })));
    expect((await screen.findByRole("status")).textContent).toContain("razao.xlsx enviado");
    const envio = pedidos.find((p) => p.rota === `POST /api/clientes/${ID}/documentos`)!;
    expect(envio.csrf).toBe("token-de-teste");
    expect(envio.corpo).toMatchObject({ arquivo: true, tipo: true, competencia: true });
    await waitFor(() => expect(pedidos.filter((p) => p.rota === `GET /api/clientes/${ID}/documentos`).length).toBe(2));
  });

  it("razão vai para a leitura conferida e explica o erro por linha", async () => {
    rotas[`POST /api/clientes/${ID}/dominio`] = {
      corpo: {
        arquivo: "razao.xlsx", tipo: "razao", lido: false, motivo: "O arquivo não foi guardado",
        conferencias: [{ id: "partidas", ok: false, texto: "Débito é diferente de crédito" }],
        erros: [{ linha: 7, motivo: "Valor inválido na conta 1.1" }],
      },
    };
    abrir(`/clientes/${ID}`);
    await abrirEnvio();
    const formulario = screen.getByRole("form", { name: "Enviar arquivos" });
    fireEvent.change(screen.getByLabelText("Tipo de arquivo"), { target: { value: "razao" } });
    fireEvent.change(formulario.querySelector<HTMLInputElement>("input[type=file]")!, { target: { files: [new File(["x"], "razao.xlsx")] } });
    fireEvent.change(screen.getByLabelText("Mês de referência"), { target: { value: "2027-03" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Enviar" })));
    expect(await screen.findByText("razao.xlsx: não foi lido. O arquivo não foi guardado")).toBeTruthy();
    expect(screen.getByText("Débito é diferente de crédito")).toBeTruthy();
    expect(screen.getByText("Valor inválido na conta 1.1")).toBeTruthy();
    expect(pedidos.find((p) => p.rota === `POST /api/clientes/${ID}/dominio`)!.corpo).toMatchObject({ arquivo: true, tipo: true, competencia: true });
  });

  it("importação mostra o relatório, inclusive o que foi recusado", async () => {
    rotas[`POST /api/clientes/${ID}/importacao`] = {
      corpo: {
        notas_importadas: [{ arquivo: "a.xml", chave: "k", numero: "10", itens: 2, divergencias: ["total diferente"], situacao: "autorizada" }],
        duplicadas: [], invalidas: [{ arquivo: "b.xml", motivo: "CNPJ de outro cliente" }], sped: [],
      },
    };
    abrir(`/clientes/${ID}`);
    await abrirEnvio();
    const formulario = screen.getByRole("form", { name: "Enviar arquivos" });
    fireEvent.change(screen.getByLabelText("Tipo de arquivo"), { target: { value: "notas" } });
    fireEvent.change(formulario.querySelector<HTMLInputElement>("input[type=file]")!, { target: { files: [new File(["<x/>"], "a.xml")] } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Enviar" })));
    expect(await screen.findByText("1 nota importada, 1 arquivo recusado")).toBeTruthy();
    expect(screen.getByText(/CNPJ de outro cliente/)).toBeTruthy();
    expect(screen.getByText(/total diferente/)).toBeTruthy();
  });

  it("falha na importação aparece como erro, sem relatório", async () => {
    rotas[`POST /api/clientes/${ID}/importacao`] = { status: 413, corpo: { detail: "Arquivos grandes demais" } };
    abrir(`/clientes/${ID}`);
    await abrirEnvio();
    const formulario = screen.getByRole("form", { name: "Enviar arquivos" });
    fireEvent.change(screen.getByLabelText("Tipo de arquivo"), { target: { value: "notas" } });
    fireEvent.change(formulario.querySelector<HTMLInputElement>("input[type=file]")!, { target: { files: [new File(["<x/>"], "a.xml")] } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Enviar" })));
    expect((await screen.findByRole("alert")).textContent).toContain("Arquivos grandes demais");
  });
});
