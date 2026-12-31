import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";

const CARLA = { id: "1", nome: "Carla", email: "carla@x.com", papel: "contador_responsavel" };
const REGRA = { tributo: "CBS", chave: "aliquota", vigencia_inicio: "2027-03-01" };

let rotas: Record<string, { status?: number; corpo: unknown }>;

beforeEach(() => {
  rotas = { "GET /api/sessao": { corpo: { usuario: CARLA } } };
  document.cookie = "csrftoken=t";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const { status = 200, corpo } = rotas[`${init.method ?? "GET"} ${url}`] ?? { status: 404, corpo: {} };
    return new Response(JSON.stringify(corpo), { status });
  });
});

const abrir = () => render(<MemoryRouter initialEntries={["/regras/importar"]}><App /></MemoryRouter>);
const enviar = async () => fireEvent.change(await screen.findByLabelText(/Escolher a planilha/), { target: { files: [new File(["x"], "regras.csv")] } });

describe("importar regras", () => {
  it("mostra o que foi cadastrado e leva à revisão", async () => {
    rotas["POST /api/regras/importacao"] = { corpo: { cadastradas: [REGRA], ja_existiam: [], diferentes: [] } };
    abrir();
    await enviar();
    expect(await screen.findByText("Cadastradas agora, falta revisar (1)")).toBeTruthy();
    expect(screen.getByText("01/03/2027")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Revisar no painel" }).getAttribute("href")).toBe("/admin/painel/regra/");
  });

  it("mostra cada linha com erro e avisa que nada entrou", async () => {
    rotas["POST /api/regras/importacao"] = { status: 422, corpo: { detail: "linha 2: valor\nlinha 3: unidade" } };
    abrir();
    await enviar();
    expect((await screen.findByRole("alert")).textContent).toContain("Nada foi cadastrado.");
    expect(screen.getByText("linha 3: unidade")).toBeTruthy();
  });

  it("não oferece o envio a quem não usa o painel", async () => {
    rotas["GET /api/sessao"] = { corpo: { usuario: { ...CARLA, papel: "usuario" } } };
    abrir();
    expect(await screen.findByText(/Só o administrador/)).toBeTruthy();
    expect(screen.queryByLabelText(/Escolher a planilha/)).toBeNull();
  });
});
