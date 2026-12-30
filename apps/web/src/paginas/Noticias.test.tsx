import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { filtroDoEndereco, frasesDaLeitura, noticiaCombina, ordenarPorData, type RespostaDeNoticias } from "@/lib/noticias";

const ANA = { id: "1", nome: "Ana", email: "ana@x.com", papel: "contador_responsavel" };
const LINK = "https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro";
const n = (id: string, titulo: string, resumo: string, publicada_em: string) => ({ id, titulo, resumo, publicada_em, link: `${LINK}/${id}`, assunto: "RTC", fonte: "Receita Federal" });
const NOTICIAS = [
  n("a", "Comunicado Conjunto RFB/CGIBS", "Texto do comunicado.", "2026-12-20T12:00:00+00:00"),
  n("b", "Simples Nacional 2027: prazo para conferir receitas termina em 20 de dezembro", "Resumo do Simples.", "2026-12-29T17:45:40+00:00"),
  n("c", "Receita Federal esclarece regras cadastrais", "Para produtores rurais.", "2026-12-25T12:00:00+00:00"),
];
const LICENCA = { nome: "CC BY-ND 3.0", url: "https://creativecommons.org/licenses/by-nd/3.0/deed.pt_BR" };
const LEITURA: RespostaDeNoticias["leitura"] = { ultima_leitura: "2026-12-30T19:30:00+00:00", origem: "rss", com_falha: false };

let corpo: unknown;
beforeEach(() => {
  corpo = { noticias: NOTICIAS, leitura: LEITURA, licenca: LICENCA };
  vi.stubGlobal("fetch", async (url: string) => {
    if (url === "/api/sessao") return new Response(JSON.stringify({ usuario: ANA }));
    if (url === "/api/noticias") return new Response(JSON.stringify(corpo));
    return new Response("{}", { status: 404 });
  });
});
const abrir = (caminho = "/noticias") => render(<MemoryRouter initialEntries={[caminho]}><App /></MemoryRouter>);

describe("regras de filtro e ordem", () => {
  it("prazos e Simples olham o título e o resumo, sem mudar o texto", () => {
    const sn = { titulo: "Mudanças no Simples Nacional", resumo: "" };
    const prazo = { titulo: "Receita amplia prazo para pagar CBS", resumo: "" };
    const nenhum = { titulo: "Comunicado Conjunto", resumo: "Sem datas" };
    expect([sn, prazo, nenhum].map((x) => noticiaCombina(x, "simples"))).toEqual([true, false, false]);
    expect([sn, prazo, nenhum].map((x) => noticiaCombina(x, "prazos"))).toEqual([false, true, false]);
    expect([sn, prazo, nenhum].map((x) => noticiaCombina(x, "todas"))).toEqual([true, true, true]);
    expect(noticiaCombina({ titulo: "x", resumo: "vale até 31 de março de 2027" }, "prazos")).toBe(true);
    expect(noticiaCombina({ titulo: "Calendário de 2027", resumo: "" }, "prazos")).toBe(true);
  });

  it("endereço desconhecido cai em Todas; a ordem é pela data, não pela do servidor", () => {
    expect(filtroDoEndereco("prazos")).toBe("prazos");
    expect(filtroDoEndereco("<script>")).toBe("todas");
    expect(filtroDoEndereco(null)).toBe("todas");
    expect(ordenarPorData(NOTICIAS).map((x) => x.id)).toEqual(["b", "c", "a"]);
  });

  it("diz quando foi a última leitura, em horário de Brasília", () => {
    expect(frasesDaLeitura(LEITURA)).toBe("Última leitura em 30 de dezembro de 2026 às 16:30");
    expect(frasesDaLeitura({ ...LEITURA, origem: "listagem" })).toContain("pela listagem da página");
    expect(frasesDaLeitura({ ultima_leitura: null, origem: null, com_falha: true })).toBe("Ainda não foi possível ler a fonte");
  });
});

describe("página Notícias", () => {
  it("destaca a mais recente e lista as demais por data, com fonte e link original", async () => {
    abrir();
    const destaque = await screen.findByRole("article");
    const titulo = within(destaque).getByRole("link");
    expect(titulo.textContent).toContain("Simples Nacional 2027: prazo para conferir receitas termina em 20 de dezembro");
    expect(titulo.getAttribute("href")).toBe(`${LINK}/b`);
    expect(titulo.getAttribute("rel")).toContain("noopener");
    expect(within(destaque).getByText("Resumo do Simples.")).toBeTruthy();
    expect(within(destaque).getByText(/Fonte: Receita Federal/)).toBeTruthy();
    const itens = within(screen.getByRole("list", { name: "" })).getAllByRole("listitem");
    expect(itens.map((li) => within(li).getByRole("link").textContent)).toEqual([
      expect.stringContaining("Receita Federal esclarece regras cadastrais"),
      expect.stringContaining("Comunicado Conjunto RFB/CGIBS"),
    ]);
    expect(screen.getByRole("heading", { level: 1, name: "Notícias da reforma" })).toBeTruthy();
    expect(screen.getByText(/Última leitura em 30 de dezembro de 2026/)).toBeTruthy();
  });

  it("mostra a licença e que o texto não é alterado", async () => {
    abrir();
    const licenca = await screen.findByRole("link", { name: "CC BY-ND 3.0" });
    expect(licenca.getAttribute("href")).toBe(LICENCA.url);
    expect(screen.getByText(/O app não altera o texto/)).toBeTruthy();
  });

  it("os filtros mostram só o que combina e ficam no endereço", async () => {
    abrir();
    await screen.findByRole("article");
    fireEvent.click(screen.getByRole("button", { name: "Simples" }));
    expect(screen.getByRole("button", { name: "Simples" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByText("Comunicado Conjunto RFB/CGIBS")).toBeNull();
    expect(screen.getByRole("article")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Todas" }));
    expect(await screen.findByText(/Comunicado Conjunto RFB\/CGIBS/)).toBeTruthy();
  });

  it("filtro sem resultado avisa e oferece voltar para Todas", async () => {
    corpo = { noticias: [NOTICIAS[0]], leitura: LEITURA, licenca: LICENCA };
    abrir("/noticias?filtro=prazos");
    expect(await screen.findByText("Nenhuma notícia neste filtro")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Prazos" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("se a fonte cai, mostra o que já estava guardado e avisa", async () => {
    corpo = { noticias: NOTICIAS, leitura: { ...LEITURA, com_falha: true }, licenca: LICENCA };
    abrir();
    expect(await screen.findByText(/Estas são as notícias já guardadas/)).toBeTruthy();
    expect(screen.getByRole("article")).toBeTruthy();
  });

  it("fonte fora do ar desde o início não quebra a página", async () => {
    corpo = { noticias: [], leitura: { ultima_leitura: null, origem: null, com_falha: true }, licenca: LICENCA };
    abrir();
    expect(await screen.findByText("Ainda não há notícias carregadas")).toBeTruthy();
    expect(screen.getByText(/não respondeu agora/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Todas" })).toBeTruthy();
  });

  it("erro do servidor aparece como erro, sem tela em branco", async () => {
    vi.stubGlobal("fetch", async (url: string) =>
      url === "/api/sessao" ? new Response(JSON.stringify({ usuario: ANA })) : new Response("{}", { status: 500 }),
    );
    abrir();
    expect(await screen.findByText("Não foi possível carregar as notícias")).toBeTruthy();
  });
});
