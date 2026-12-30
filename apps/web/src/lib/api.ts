import "server-only";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

export const COOKIE = "agentico_sessao";
const URL_API = process.env.AGENTICO_API_URL ?? "http://localhost:8000";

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
  } catch {}
  return "Não foi possível concluir";
}

/** Chama a API com o token da sessão. Sem sessão ou com sessão vencida, manda para o login. */
export async function chamar(caminho: string, init: RequestInit = {}): Promise<Response> {
  const token = (await cookies()).get(COOKIE)?.value;
  if (!token) redirect("/login");
  let r: Response;
  try {
    r = await fetch(`${URL_API}${caminho}`, { ...init, cache: "no-store", headers: { ...init.headers, Authorization: `Bearer ${token}` } });
  } catch {
    throw new ErroDaApi(503, "Não foi possível falar com o servidor");
  }
  if (r.status === 401) redirect("/login?expirou=1");
  return r;
}

export async function chamarJson<T>(caminho: string): Promise<T> {
  const r = await chamar(caminho);
  if (!r.ok) throw new ErroDaApi(r.status, await mensagemDoErro(r));
  return (await r.json()) as T;
}

export async function entrarNaApi(email: string, senha: string): Promise<{ token: string } | { erro: string }> {
  let r: Response;
  try {
    r = await fetch(`${URL_API}/login`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ email, senha }), cache: "no-store" });
  } catch {
    return { erro: "Não foi possível falar com o servidor" };
  }
  if (!r.ok) return { erro: await mensagemDoErro(r) };
  return { token: ((await r.json()) as { token: string }).token };
}
