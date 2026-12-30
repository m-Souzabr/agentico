import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { itensMenu } from "@/design/menu";
import { App } from "./App";
import { destino } from "./paginas/Login";

const ANA = { id: "1", nome: "Ana", email: "ana@x.com", papel: "contador_responsavel" };
const PARECER = {
  id: "11111111-1111-4111-8111-111111111111", cliente_id: "2", cliente_nome: "Serra Fina", titulo: "Simulação IBS", competencia: "2027-03-01",
  validade: null, vencido: false, estado: "revisar", aprovado_em: "2027-03-08T12:00:00-03:00", versao: 1,
};
type Resposta = { status?: number; corpo?: unknown };
let rotas: Record<string, Resposta>;
let pedidos: { rota: string; csrf: string | null; corpo: unknown }[];

const json = ({ status = 200, corpo = {} }: Resposta) => new Response(status === 204 ? null : JSON.stringify(corpo), { status });

beforeEach(() => {
  rotas = { "GET /api/sessao": { corpo: { usuario: ANA } }, "GET /api/clientes": { corpo: [] }, "GET /api/pareceres": { corpo: [PARECER] } };
  pedidos = [];
  document.cookie = "csrftoken=token-de-teste";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const rota = `${init.method ?? "GET"} ${url}`;
    pedidos.push({ rota, csrf: new Headers(init.headers).get("X-CSRFToken"), corpo: init.body ? JSON.parse(init.body as string) : null });
    return json(rotas[rota] ?? { status: 404, corpo: { detail: "Endereço não encontrado" } });
  });
});

const abrir = (caminho: string) => render(<MemoryRouter initialEntries={[caminho]}><App /></MemoryRouter>);

async function entrar() {
  fireEvent.change(await screen.findByLabelText("E-mail"), { target: { value: " ana@x.com " } });
  fireEvent.change(screen.getByLabelText("Senha"), { target: { value: "uma-senha-longa-123" } });
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Entrar" })));
}

describe("acesso", () => {
  it("sem sessão mostra o login e, depois dele, volta à página pedida", async () => {
    rotas["GET /api/sessao"] = { corpo: { usuario: null } };
    rotas["POST /api/login"] = { corpo: { usuario: ANA } };
    abrir("/pareceres");
    await entrar();
    expect(await screen.findByRole("link", { name: "Simulação IBS" })).toBeTruthy();
    const login = pedidos.find((p) => p.rota === "POST /api/login")!;
    expect(login).toMatchObject({ csrf: "token-de-teste", corpo: { email: "ana@x.com", senha: "uma-senha-longa-123" } });
  });

  it("mostra o erro do servidor no login", async () => {
    rotas["GET /api/sessao"] = { corpo: { usuario: null } };
    rotas["POST /api/login"] = { status: 429, corpo: { detail: "Muitas tentativas. Aguarde alguns minutos" } };
    abrir("/login");
    await entrar();
    expect((await screen.findByRole("alert")).textContent).toContain("Muitas tentativas");
  });

  it("sessão vencida no meio do uso leva ao login com aviso", async () => {
    rotas["GET /api/clientes"] = { status: 401, corpo: { detail: "x" } };
    abrir("/");
    expect((await screen.findByRole("status")).textContent).toBeTruthy();
    expect(await screen.findByText(/sessão expirou/)).toBeTruthy();
  });

  it("sair encerra no servidor; se falhar, avisa e continua dentro", async () => {
    rotas["POST /api/logout"] = { status: 500 };
    abrir("/");
    fireEvent.click(await screen.findByRole("button", { name: "Sair" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Não saiu");
    rotas["POST /api/logout"] = { status: 204 };
    fireEvent.click(screen.getByRole("button", { name: "Sair" }));
    expect(await screen.findByRole("heading", { name: "Entrar no Agentico" })).toBeTruthy();
  });

  it("servidor fora do ar oferece tentar de novo", async () => {
    rotas["GET /api/sessao"] = { status: 503 };
    abrir("/");
    const botao = await screen.findByRole("button", { name: "Tentar de novo" });
    rotas["GET /api/sessao"] = { corpo: { usuario: ANA } };
    fireEvent.click(botao);
    expect(await screen.findByRole("heading", { name: "Sua carteira ainda está vazia" })).toBeTruthy();
  });

  it("o endereço de volta nunca sai do app", () => {
    expect(destino("/admin/", undefined)).toEqual({ fora: true, caminho: "/admin/" });
    expect(destino("https://outro.example", "//outro.example")).toEqual({ fora: false, caminho: "/" });
    expect(destino(null, "/pareceres?busca=a")).toEqual({ fora: false, caminho: "/pareceres?busca=a" });
  });

  it("o painel só aparece para quem pode abrir", async () => {
    const { unmount } = abrir("/");
    expect((await screen.findByRole("link", { name: "Painel" })).getAttribute("href")).toBe("/admin/");
    unmount();
    rotas["GET /api/sessao"] = { corpo: { usuario: { ...ANA, papel: "usuario" } } };
    abrir("/");
    await screen.findByRole("button", { name: "Sair" });
    expect(screen.queryByRole("link", { name: "Painel" })).toBeNull();
  });
});

describe("páginas", () => {
  it.each(itensMenu.map((i) => [i.rotulo, i.href]))("o menu %s leva a uma página que existe", async (_rotulo, href) => {
    abrir(href);
    await screen.findByRole("navigation", { name: "Principal" });
    expect(screen.queryByText("Página não encontrada")).toBeNull();
    expect(screen.getByRole("heading", { level: 1 })).toBeTruthy();
  });

  it("endereço desconhecido avisa", async () => {
    abrir("/nao-existe");
    expect(await screen.findByText("Página não encontrada")).toBeTruthy();
  });

  it("a busca de pareceres vai para o servidor", async () => {
    rotas["GET /api/pareceres?busca=serra%20fina"] = { corpo: [] };
    abrir("/pareceres");
    expect(await screen.findByRole("heading", { name: "1 parecer pede revisão" })).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "serra fina" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Buscar" })));
    expect(await screen.findByText("Nenhum parecer encontrado")).toBeTruthy();
  });

  it("abre o parecer, alterna para o .md e baixa pela API", async () => {
    rotas[`GET /api/pareceres/${PARECER.id}`] = {
      corpo: { ...PARECER, conteudo_md: "# S\n\n## Conclusão\nFora do DAS sobra mais.\n", fontes: ["balancete.pdf"], regras: [], aprovador: "Marcia", versoes: [] },
    };
    abrir(`/pareceres/${PARECER.id}`);
    expect(await screen.findByText("Fora do DAS sobra mais.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Baixar .md" }).getAttribute("href")).toBe(`/api/pareceres/${PARECER.id}/arquivo`);
    fireEvent.click(screen.getByRole("link", { name: "Arquivo .md" }));
    await waitFor(() => expect(screen.getByLabelText("Conteúdo do arquivo .md").textContent).toContain("## Conclusão"));
  });

  it("parecer inexistente ou de outro escritório mostra que não existe", async () => {
    abrir("/pareceres/22222222-2222-4222-8222-222222222222");
    expect(await screen.findByText("Parecer não encontrado")).toBeTruthy();
  });
});
