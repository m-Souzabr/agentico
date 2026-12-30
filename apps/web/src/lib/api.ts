export class ErroDaApi extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Mensagem segura de mostrar ao usuário: usa o texto do servidor só quando ele é de validação (4xx). */
export async function mensagemDoErro(r: Response): Promise<string> {
  if (r.status >= 500) return "O servidor não conseguiu concluir. Tente de novo em instantes";
  try {
    const corpo = (await r.json()) as { detail?: unknown };
    if (typeof corpo.detail === "string") return corpo.detail;
  } catch {
    // corpo sem JSON: fica a mensagem geral
  }
  return "Não foi possível concluir";
}

export function lerCookie(nome: string, cookies = document.cookie): string {
  const par = cookies.split("; ").find((c) => c.startsWith(`${nome}=`));
  return par ? decodeURIComponent(par.slice(nome.length + 1)) : "";
}

/**
 * Chama a API do mesmo endereço. O navegador manda o cookie da sessão, que o JavaScript não lê;
 * nas mudanças vai junto o token de CSRF. Qualquer resposta de erro vira `ErroDaApi`.
 */
export async function chamar(caminho: string, init: RequestInit = {}): Promise<Response> {
  const cabecalhos = new Headers(init.headers);
  if ((init.method ?? "GET") !== "GET") cabecalhos.set("X-CSRFToken", lerCookie("csrftoken"));
  let r: Response;
  try {
    r = await fetch(`/api${caminho}`, { ...init, credentials: "same-origin", headers: cabecalhos });
  } catch (e) {
    if (init.signal?.aborted) throw e;
    throw new ErroDaApi(503, "Não foi possível falar com o servidor");
  }
  if (!r.ok) throw new ErroDaApi(r.status, await mensagemDoErro(r));
  return r;
}

export async function chamarJson<T>(caminho: string, init?: RequestInit): Promise<T> {
  return (await (await chamar(caminho, init)).json()) as T;
}

export function enviarJson(caminho: string, corpo?: unknown): Promise<Response> {
  return chamar(caminho, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(corpo ?? {}) });
}
