import { describe, expect, it, vi } from "vitest";
import { lerEventos, receberTexto } from "./fluxo";

const corpo = (bytes: Uint8Array, tamanho: number) =>
  new ReadableStream<Uint8Array>({
    start(c) {
      for (let i = 0; i < bytes.length; i += tamanho) c.enqueue(bytes.slice(i, i + tamanho));
      c.close();
    },
  });
const TEXTO = 'data: {"texto":"análise "}\n\ndata: {"texto":"pronta"}\n\nevent: fim\ndata: {}\n\n';
const bytes = (t: string) => new TextEncoder().encode(t);

describe("resposta aos poucos", () => {
  it.each([1, 7, 1000])("junta eventos e acentos partidos em pedaços de %i bytes", async (tamanho) => {
    const lidos = [];
    for await (const e of lerEventos(corpo(bytes(TEXTO), tamanho))) lidos.push(e);
    expect(lidos).toEqual([
      { tipo: "message", dados: { texto: "análise " } },
      { tipo: "message", dados: { texto: "pronta" } },
      { tipo: "fim", dados: {} },
    ]);
  });

  it("entrega cada pedaço e avisa quando a conexão cai antes do fim", async () => {
    vi.stubGlobal("fetch", async () => new Response(corpo(bytes(TEXTO), 5)));
    const partes: string[] = [];
    await receberTexto("/x", (t) => partes.push(t));
    expect(partes).toEqual(["análise ", "pronta"]);
    vi.stubGlobal("fetch", async () => new Response(corpo(bytes(TEXTO.split("event:")[0]!), 5)));
    await expect(receberTexto("/x", () => {})).rejects.toThrow("interrompida");
  });
});
