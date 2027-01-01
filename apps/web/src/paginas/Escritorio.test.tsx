import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";

const CARLA = { id: "1", nome: "Carla", email: "carla@x.com", papel: "contador_responsavel" };
const DADOS = { nome: "Prado", logo: null, crc: null, pode_mudar_logo: true, pode_mudar_crc: true };

let rotas: Record<string, { status?: number; corpo: unknown }>;
let enviados: { rota: string; corpo: unknown }[];

beforeEach(() => {
  enviados = [];
  rotas = { "GET /api/sessao": { corpo: { usuario: CARLA } }, "GET /api/escritorio": { corpo: DADOS } };
  document.cookie = "csrftoken=t";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const rota = `${init.method ?? "GET"} ${url}`;
    enviados.push({ rota, corpo: init.body });
    const { status = 200, corpo } = rotas[rota] ?? { status: 404, corpo: {} };
    return new Response(JSON.stringify(corpo), { status });
  });
});

const abrir = () => render(<MemoryRouter initialEntries={["/escritorio"]}><App /></MemoryRouter>);

describe("escritório", () => {
  it("salva o CRC e mostra como ficou", async () => {
    rotas["POST /api/escritorio/crc"] = { corpo: { ...DADOS, crc: "SP-123456/O-7" } };
    abrir();
    fireEvent.change(await screen.findByLabelText(/Número do registro/), { target: { value: "sp-123456/o-7" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar CRC" }));
    expect(await screen.findByText("CRC salvo.")).toBeTruthy();
    expect((screen.getByLabelText(/Número do registro/) as HTMLInputElement).value).toBe("SP-123456/O-7");
    expect(enviados.at(-1)).toEqual({ rota: "POST /api/escritorio/crc", corpo: JSON.stringify({ crc: "sp-123456/o-7" }) });
  });

  it("envia, mostra e remove a logo; erro do servidor aparece", async () => {
    rotas["POST /api/escritorio/logo"] = { corpo: { ...DADOS, logo: "data:image/png;base64,AA" } };
    rotas["DELETE /api/escritorio/logo"] = { status: 403, corpo: { detail: "Sem permissão" } };
    abrir();
    fireEvent.change(await screen.findByLabelText(/Escolher a logo/), { target: { files: [new File(["x"], "logo.png")] } });
    expect(await screen.findByRole("img", { name: "Logo de Prado" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remover a logo" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Sem permissão");
  });

  it("quem não pode mudar só vê", async () => {
    rotas["GET /api/escritorio"] = { corpo: { ...DADOS, pode_mudar_logo: false, pode_mudar_crc: false } };
    abrir();
    expect(await screen.findByText(/informa o próprio CRC/)).toBeTruthy();
    expect(screen.queryByLabelText(/Escolher a logo/)).toBeNull();
  });
});
