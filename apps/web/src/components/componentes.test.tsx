import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { itensMenu } from "@/design/menu";
import { Abas } from "./Abas";
import { BarraDivergente } from "./BarraDivergente";
import { Carregando, Erro, Vazio } from "./Estado";
import { Filtro } from "./Filtro";
import { MenuView } from "./Menu";
import { Tabela } from "./Tabela";

const menu = (caminho: string) => renderToStaticMarkup(<MemoryRouter><MenuView caminho={caminho} /></MemoryRouter>);

describe("Menu", () => {
  it("é uma navegação rotulada, com links reais para as páginas", () => {
    const html = menu("/");
    expect(html).toContain('<nav aria-label="Principal"');
    for (const item of itensMenu) expect(html).toContain(`href="${item.href}"`);
    expect((html.match(/<a /g) ?? []).length).toBe(itensMenu.length);
  });

  it("marca só a página atual com aria-current", () => {
    const html = menu("/pareceres");
    expect((html.match(/aria-current="page"/g) ?? []).length).toBe(1);
    expect(html).toMatch(/aria-current="page"[^>]*>(?:(?!<\/a>).)*Pareceres/s);
  });

  it("esconde os ícones dos leitores de tela", () => {
    expect(menu("/")).toContain('aria-hidden="true"');
  });
});

describe("Estados", () => {
  it("carregando avisa o leitor de tela sem interromper", () => {
    const html = renderToStaticMarkup(<Carregando texto="Lendo arquivos" />);
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain("Lendo arquivos…");
  });

  it("erro é anunciado como alerta e traz o detalhe e a ação", () => {
    const html = renderToStaticMarkup(
      <Erro titulo="Falhou" detalhe="Arquivo inválido">
        <button>Tentar de novo</button>
      </Erro>,
    );
    expect(html).toContain('role="alert"');
    expect(html).toContain("Arquivo inválido");
    expect(html).toContain("Tentar de novo");
  });

  it("vazio explica o que fazer e não anuncia como erro", () => {
    const html = renderToStaticMarkup(<Vazio titulo="Nenhum cliente">Importe do Domínio</Vazio>);
    expect(html).toContain("Nenhum cliente");
    expect(html).toContain("Importe do Domínio");
    expect(html).not.toContain("alert");
  });
});

describe("Tabela e barra", () => {
  const html = renderToStaticMarkup(
    <Tabela
      legenda="Impacto"
      linhas={[{ id: "1", nome: "A", v: 10 }]}
      chave={(l) => l.id}
      colunas={[
        { cabecalho: "Cliente", celula: (l) => l.nome },
        { cabecalho: "Valor", numerica: true, celula: (l) => l.v },
      ]}
    />,
  );

  it("tem legenda, cabeçalhos de coluna e títulos de linha", () => {
    expect(html).toContain("<caption");
    expect(html).toContain('scope="col"');
    expect(html).toMatch(/<th[^>]*scope="row"[^>]*>A<\/th>/);
  });

  it("a barra tem descrição textual e respeita o lado do valor", () => {
    const neg = renderToStaticMarkup(<BarraDivergente valor={-5} maximo={10} descricao="paga mais" />);
    const pos = renderToStaticMarkup(<BarraDivergente valor={5} maximo={10} descricao="ganha" />);
    expect(neg).toContain('role="img"');
    expect(neg).toContain('aria-label="paga mais"');
    expect(neg).toContain("barra-neg");
    expect(pos).toContain("barra-pos");
    expect(renderToStaticMarkup(<BarraDivergente valor={999} maximo={10} descricao="x" />)).toContain("width:50%");
  });
});

describe("Filtro", () => {
  it("é um botão com estado pressionado legível", () => {
    const html = renderToStaticMarkup(<Filtro rotulo="Ganham" ativo aoEscolher={() => {}} />);
    expect(html).toContain('type="button"');
    expect(html).toContain('aria-pressed="true"');
  });
});

describe("Abas", () => {
  const abas = [
    { id: "a", rotulo: "Primeira", conteudo: <input aria-label="campo" /> },
    { id: "b", rotulo: "Segunda", conteudo: <p>dois</p> },
  ];

  it("troca pelo clique e pelas setas, sem apagar o que foi digitado", async () => {
    render(<MemoryRouter><Abas rotulo="Teste" abas={abas} /></MemoryRouter>);
    const [primeira, segunda] = screen.getAllByRole("tab") as [HTMLElement, HTMLElement];
    fireEvent.change(screen.getByLabelText("campo"), { target: { value: "x" } });
    fireEvent.click(segunda);
    expect(segunda.getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("tabpanel").textContent).toBe("dois");
    segunda.focus();
    fireEvent.keyDown(segunda, { key: "ArrowRight" });
    await waitFor(() => expect(primeira.getAttribute("aria-selected")).toBe("true"));
    expect(screen.getByLabelText<HTMLInputElement>("campo").value).toBe("x");
  });
});
