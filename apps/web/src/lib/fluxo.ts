import { chamar } from "./api";

export type Evento = { tipo: string; dados: unknown };

/** Lê eventos enviados aos poucos (`text/event-stream`), mesmo quando um evento chega partido em dois pedaços. */
export async function* lerEventos(corpo: ReadableStream<Uint8Array>): AsyncGenerator<Evento> {
  const leitor = corpo.getReader();
  const texto = new TextDecoder();
  let resto = "";
  try {
    for (;;) {
      const { done, value } = await leitor.read();
      if (done) return;
      resto += texto.decode(value, { stream: true });
      const blocos = resto.split("\n\n");
      resto = blocos.pop()!;
      for (const bloco of blocos) {
        let tipo = "message";
        const dados: string[] = [];
        for (const linha of bloco.split("\n")) {
          if (linha.startsWith("event: ")) tipo = linha.slice(7);
          else if (linha.startsWith("data: ")) dados.push(linha.slice(6));
        }
        if (dados.length) yield { tipo, dados: JSON.parse(dados.join("\n")) };
      }
    }
  } finally {
    await leitor.cancel().catch(() => {});
  }
}

/** Chama `aoReceber` a cada pedaço de texto. Falha se a conexão cair antes do evento `fim`. */
export async function receberTexto(caminho: string, aoReceber: (texto: string) => void, init?: RequestInit): Promise<void> {
  const r = await chamar(caminho, init);
  for await (const e of lerEventos(r.body!)) {
    if (e.tipo === "fim") return;
    aoReceber((e.dados as { texto: string }).texto);
  }
  throw new Error("A resposta foi interrompida");
}
