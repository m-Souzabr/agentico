import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { emReais, erroDosArquivos, oQueFalta, perguntas, tituloDasEmpresas, type Empresa, type Importacao, type Mes } from "@/lib/importarClientes";

const ANA = { id: "1", nome: "Ana", email: "ana@x.com", papel: "usuario" };
const mes = (x: Partial<Mes> = {}): Mes => ({ competencia: "2026-10-01", receita: "20000.00", compras: "500.00", folha: null, fecha: true, aproximados: ["compras"], origens: { receita: "out.xls: linha 12" }, avisos: [], duvidas: [], ...x });
const empresa = (x: Partial<Empresa> = {}): Empresa => ({ id: "e1", cnpj: "11222333000181", nome: "Farmácia Exemplo", regime: "simples", situacao: "", escolhida: true, ja_na_carteira: false, entrou_agora: false, cliente_id: null, tem_balancete: true, meses: [mes()], ...x });
const importacao = (x: Partial<Importacao> = {}): Importacao => ({ id: "i1", estado: "aberta", adicionada_em: null, empresas: [empresa()], arquivos: [], pendencias: [], ...x });
const DUVIDA = { codigo: "515", nome: "BONIFICAÇÕES RECEBIDAS", valor: "300.00", resposta: null };

let rotas: Record<string, { status?: number; corpo?: unknown }>;
let pedidos: { rota: string; corpo: unknown }[];

beforeEach(() => {
  rotas = { "GET /api/sessao": { corpo: { usuario: ANA } }, "GET /api/clientes": { corpo: [] }, "GET /api/importacoes": { corpo: { aberta: null, ultima: null } } };
  pedidos = [];
  document.cookie = "csrftoken=t";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const rota = `${init.method ?? "GET"} ${url}`;
    pedidos.push({ rota, corpo: init.body instanceof FormData ? [...init.body.keys()] : init.body ? JSON.parse(init.body as string) : null });
    const { status = 200, corpo = {} } = rotas[rota] ?? { status: 404, corpo: { detail: "Não encontrado" } };
    return new Response(JSON.stringify(corpo), { status });
  });
});

const abrir = (aberta: Importacao | null = null, ultima: Importacao | null = null) => {
  rotas["GET /api/importacoes"] = { corpo: { aberta, ultima } };
  render(<MemoryRouter initialEntries={["/clientes/importar"]}><App /></MemoryRouter>);
};
const irPara = async (etapa: string) => fireEvent.click(within(await screen.findByRole("navigation", { name: "Etapas" })).getByRole("button", { name: new RegExp(etapa) }));
const arquivo = (nome: string, tamanho = 5) => Object.defineProperty(new File(["x"], nome), "size", { value: tamanho });

describe("regras da tela", () => {
  it("vazio é 'não achei', nunca zero", () => {
    expect(emReais(null)).toBe("Não achei");
    expect(emReais("0.00")).toBe("R$ 0,00");
    expect(emReais("123456.78")).toBe("R$ 123.456,78");
  });

  it("limites dos arquivos", () => {
    expect(erroDosArquivos([])).toBe("Escolha ao menos um arquivo");
    expect(erroDosArquivos([arquivo("g.xls", 11 * 1024 * 1024)])).toBe("g.xls passa de 10 MB");
    expect(erroDosArquivos(Array.from({ length: 101 }, () => arquivo("a.xls")))).toContain("até 100");
    expect(erroDosArquivos([arquivo("a.xls")])).toBeNull();
  });

  it("a mesma conta em dois meses vira uma pergunta só", () => {
    const e = empresa({ meses: [mes({ duvidas: [DUVIDA] }), mes({ competencia: "2026-11-01", duvidas: [DUVIDA] })] });
    expect(perguntas([e]).map((p) => p.total)).toEqual([600]);
  });

  it("título e o que falta", () => {
    expect(tituloDasEmpresas(null)).toContain("Traga a lista");
    expect(tituloDasEmpresas(importacao({ empresas: [empresa(), empresa({ id: "e2", ja_na_carteira: true })] }))).toBe("2 empresas lidas, 1 é nova");
    expect(oQueFalta([empresa()])).toHaveLength(1);
    expect(oQueFalta([empresa({ tem_balancete: false, regime: null })])).toHaveLength(3);
  });
});

describe("página Importar do Domínio", () => {
  it("mostra as instruções e, no primeiro envio, começa a importação", async () => {
    abrir();
    expect(await screen.findByText("Gerenciador de Relatórios", { exact: false })).toBeTruthy();
    rotas["POST /api/importacoes"] = { corpo: { aberta: importacao({ empresas: [] }), ultima: null } };
    rotas["POST /api/importacoes/i1/empresas"] = { corpo: { importacao: importacao(), avisos: ["Linha 5 (X): sem CNPJ, não entra."] } };
    fireEvent.change(screen.getByLabelText(/Soltar a relação/), { target: { files: [arquivo("r.xlsx")] } });
    expect(await screen.findByRole("heading", { name: "1 empresa lida, 1 é nova" })).toBeTruthy();
    expect(screen.getByText("Linha 5 (X): sem CNPJ, não entra.")).toBeTruthy();
    expect(pedidos.filter((p) => p.rota.startsWith("POST")).map((p) => p.rota)).toEqual(["POST /api/importacoes", "POST /api/importacoes/i1/empresas"]);
  });

  it("deixa escolher quem entra e esconde quem já é cliente", async () => {
    abrir(importacao({ empresas: [empresa(), empresa({ id: "e2", nome: "Antiga", ja_na_carteira: true, escolhida: false, meses: [] })] }));
    rotas["POST /api/importacoes/i1/empresas/e1"] = { corpo: { importacao: importacao({ empresas: [empresa({ escolhida: false })] }) } };
    const caixa = await screen.findByRole<HTMLInputElement>("checkbox", { name: /Farmácia Exemplo/ });
    expect(screen.queryByText("Antiga")).toBeNull();
    expect(screen.getByText(/1 já está no app e não se repete/)).toBeTruthy();
    fireEvent.click(caixa);
    await waitFor(() => expect(screen.getByRole<HTMLInputElement>("checkbox").checked).toBe(false));
    expect(pedidos.at(-1)).toEqual({ rota: "POST /api/importacoes/i1/empresas/e1", corpo: { escolhida: false } });
  });

  it("envia vários balancetes, mostra os recusados e liga o que veio sem CNPJ", async () => {
    abrir(importacao());
    await irPara("Balancetes");
    expect(screen.getByText("Desconsiderar zeramento")).toBeTruthy();
    const solto = { id: "a1", nome: "b.xls", tipo: "balancete" as const, competencia: "2026-10-01", empresa_id: null, empresa_no_arquivo: "FARMACIA" };
    rotas["POST /api/importacoes/i1/arquivos"] = { corpo: { importacao: importacao({ arquivos: [solto] }), recusados: [{ arquivo: "x.pdf", motivo: "Não é balancete" }] } };
    rotas["POST /api/importacoes/i1/arquivos/a1/ligar"] = { corpo: { importacao: importacao({ arquivos: [{ ...solto, empresa_id: "e1" }] }) } };
    fireEvent.change(screen.getByLabelText(/Soltar todos/), { target: { files: [arquivo("b.xls"), arquivo("x.pdf")] } });
    expect(await screen.findByText("x.pdf: Não é balancete")).toBeTruthy();
    expect(pedidos.find((p) => p.rota.endsWith("/arquivos"))?.corpo).toEqual(["arquivos", "arquivos"]);
    fireEvent.change(screen.getByLabelText(/De qual empresa é o arquivo b.xls/), { target: { value: "11222333000181" } });
    await waitFor(() => expect(screen.queryByLabelText(/De qual empresa/)).toBeNull());
  });

  it("confere os números, com o que é aproximado, e pergunta a conta duvidosa", async () => {
    abrir(importacao({ empresas: [empresa({ meses: [mes({ fecha: false, avisos: ["O balancete não fecha."], duvidas: [DUVIDA] })] })] }));
    rotas["POST /api/importacoes/i1/respostas"] = { corpo: { importacao: importacao({ empresas: [empresa({ meses: [mes({ duvidas: [{ ...DUVIDA, resposta: "venda" }] })] })] }) } };
    await irPara("Conferir");
    expect(screen.getByRole("heading", { name: "1 conta precisa da sua resposta" })).toBeTruthy();
    const tabela = within(screen.getByRole("table"));
    expect(tabela.getByText("R$ 20.000,00")).toBeTruthy();
    expect(tabela.getByText("Não achei")).toBeTruthy();
    expect(tabela.getByText("Balancete não fecha")).toBeTruthy();
    expect(screen.getByText("O balancete não fecha.")).toBeTruthy();
    fireEvent.change(screen.getByRole("combobox", { name: /^O que é BONIFICAÇÕES RECEBIDAS/ }), { target: { value: "venda" } });
    expect(await screen.findByRole("heading", { name: "Os números estão conferidos" })).toBeTruthy();
    expect(pedidos.at(-1)?.corpo).toEqual({ empresa_id: "e1", codigo: "515", nome: "BONIFICAÇÕES RECEBIDAS", resposta: "venda" });
  });

  it("não deixa adicionar com pendência", async () => {
    abrir(importacao({ pendencias: ["Responda sobre 1 conta de X na etapa 3."] }));
    await irPara("Adicionar");
    expect(screen.getByText("Responda sobre 1 conta de X na etapa 3.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Adicionar à carteira" })).toBeNull();
  });

  it("adiciona, mostra o que falta e permite desfazer", async () => {
    abrir(importacao({ empresas: [empresa({ tem_balancete: false, meses: [] })] }));
    rotas["POST /api/importacoes/i1/adicionar"] = { corpo: { importacao: importacao({ estado: "adicionada", empresas: [empresa({ cliente_id: "c1", tem_balancete: false, meses: [] })] }) } };
    rotas["POST /api/importacoes/i1/desfazer"] = { corpo: { importacao: importacao() } };
    await irPara("Adicionar");
    expect(screen.getByText(/entra sem estimativa/)).toBeTruthy();
    expect(screen.getByText(/As notas em XML/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Adicionar à carteira" }));
    expect(await screen.findByRole("heading", { name: "1 empresa adicionada" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Farmácia Exemplo" }).getAttribute("href")).toBe("/clientes/c1");
    fireEvent.click(screen.getByRole("button", { name: "Desfazer" }));
    fireEvent.click(await screen.findByRole("button", { name: "Desfazer importação" }));
    expect(await screen.findByRole("navigation", { name: "Etapas" })).toBeTruthy();
  });

  it("oferece desfazer a última e mostra o motivo quando não dá", async () => {
    abrir(null, importacao({ id: "i0", estado: "adicionada", adicionada_em: "2026-12-30T12:00:00Z" }));
    rotas["POST /api/importacoes/i0/desfazer"] = { status: 422, corpo: { detail: "Não dá para desfazer: já há trabalho novo em X" } };
    fireEvent.click(await screen.findByRole("button", { name: "Desfazer a última importação" }));
    fireEvent.click(await screen.findByRole("button", { name: "Desfazer importação" }));
    expect((await screen.findByRole("alert")).textContent).toContain("já há trabalho novo em X");
  });
});
