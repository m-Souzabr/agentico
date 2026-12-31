import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";

const ANA = { id: "1", nome: "Ana", email: "ana@x.com", papel: "usuario" };
const CLIENTE = { id: "c1", nome: "Campo Largo", cnpj: "11222333000181", regime: "simples", n_documentos: 0, ultima_competencia: null, tem_balancete: false, tem_xml: false, dados_faltando: true, proximo_passo: "x" };
const rel = (tipo: string, titulo: string, lido: boolean) => ({ tipo, titulo, lido, arquivo: lido ? `${tipo}.xlsx` : null, importado_em: lido ? "2027-03-10T18:30:00Z" : null });

let situacao: unknown;
let envio: unknown;
let enviados: FormData[];

beforeEach(() => {
  enviados = [];
  situacao = { competencia: "2027-03-01", ultima_importacao: null, relatorios: [rel("balancete", "Balancete", false), rel("razao", "Razão", false), rel("plano", "Plano de contas", false)] };
  envio = {};
  document.cookie = "csrftoken=t";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const rota = `${init.method ?? "GET"} ${url.split("?")[0]}`;
    const json = (c: unknown) => new Response(JSON.stringify(c), { status: 200 });
    if (rota === "GET /api/sessao") return json({ usuario: ANA });
    if (rota === "GET /api/clientes") return json([CLIENTE]);
    if (rota === "GET /api/clientes/c1/dominio") return json(situacao);
    if (rota === "POST /api/clientes/c1/dominio") {
      enviados.push(init.body as FormData);
      return json(envio);
    }
    return new Response(JSON.stringify({ detail: "Endereço não encontrado" }), { status: 404 });
  });
});

const abrir = () => render(<MemoryRouter initialEntries={["/dominio"]}><App /></MemoryRouter>);

describe("página Domínio", () => {
  it("mostra lido ou faltando, as instruções e o aviso de que o app não entra no Domínio", async () => {
    situacao = { competencia: "2027-03-01", ultima_importacao: "2027-03-10T18:30:00Z", relatorios: [rel("balancete", "Balancete", true), rel("razao", "Razão", false), rel("plano", "Plano de contas", false)] };
    abrir();
    expect(await screen.findByText(/Última importação: 10\/03\/2027 15:30/)).toBeTruthy();
    expect(screen.getByText("Lido")).toBeTruthy();
    expect(screen.getAllByText("Faltando")).toHaveLength(2);
    expect(screen.getByText(/não entra no Domínio, não guarda a sua senha/)).toBeTruthy();
    expect(screen.getByText("Clique em Salvar como Excel.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Como salvar no Domínio" }));
    fireEvent.click(screen.getByRole("button", { name: "PDF" }));
    expect(screen.getByText("Clique em Salvar em PDF.")).toBeTruthy();
    expect(screen.getByText(/Em PDF, o app lê só o balancete/)).toBeTruthy();
    expect(screen.getByText("Débito e crédito batem")).toBeTruthy();
  });

  it("envia o arquivo com o tipo e o mês e explica o erro por linha", async () => {
    envio = {
      arquivo: "bal.xlsx", tipo: "balancete", lido: false, motivo: "O arquivo não foi guardado. Corrija o relatório no Domínio e envie de novo",
      conferencias: [{ id: "empresa", ok: true, texto: "A empresa do relatório é a do cliente" }, { id: "partidas", ok: false, texto: "Débito (R$ 10,00) é diferente de crédito (R$ 9,00)" }],
      erros: [{ linha: 7, motivo: "Valor inválido na conta 1.1" }],
    };
    abrir();
    const campo = await screen.findByLabelText("Enviar Balancete");
    const arquivo = new File(["x"], "bal.xlsx");
    await act(async () => fireEvent.change(campo, { target: { files: [arquivo] } }));
    const resultado = await screen.findByText(/bal\.xlsx: não foi lido/);
    expect(resultado.textContent).toContain("Corrija o relatório no Domínio");
    expect(screen.getByText(/Débito \(R\$ 10,00\) é diferente de crédito/)).toBeTruthy();
    const linha = screen.getByRole("cell", { name: "Valor inválido na conta 1.1" }).closest("tr")!;
    expect(within(linha).getByText("7")).toBeTruthy();
    expect(enviados).toHaveLength(1);
    expect(enviados[0]!.get("tipo")).toBe("balancete");
    expect(enviados[0]!.get("competencia")).toMatch(/^\d{4}-\d{2}$/);
    expect((enviados[0]!.get("arquivo") as File).name).toBe("bal.xlsx");
  });

  it("depois de um envio lido, busca a situação de novo", async () => {
    envio = { arquivo: "bal.xlsx", tipo: "balancete", lido: true, linhas: 2, conferencias: [], erros: [] };
    abrir();
    const campo = await screen.findByLabelText("Enviar Balancete");
    situacao = { competencia: "2027-03-01", ultima_importacao: "2027-03-10T18:30:00Z", relatorios: [rel("balancete", "Balancete", true), rel("razao", "Razão", false), rel("plano", "Plano de contas", false)] };
    await act(async () => fireEvent.change(campo, { target: { files: [new File(["x"], "bal.xlsx")] } }));
    await waitFor(() => expect(screen.getByText("Lido")).toBeTruthy());
    expect(screen.getByText("bal.xlsx: lido, 2 linhas")).toBeTruthy();
  });
});
