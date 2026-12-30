import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { itensMenu } from "@/design/menu";
import { BarraDivergente } from "./BarraDivergente";
import { Carregando, Erro, Vazio } from "./Estado";
import { Filtro } from "./Filtro";
import { MenuView } from "./Menu";
import { Tabela } from "./Tabela";

vi.mock("next/link", () => ({
  default: ({ href, children, ...resto }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...resto}>
      {children}
    </a>
  ),
}));

describe("Menu", () => {
  it("é uma navegação rotulada, com links reais para as seis páginas", () => {
    const html = renderToStaticMarkup(<MenuView caminho="/" />);
    expect(html).toContain('<nav aria-label="Principal"');
    for (const item of itensMenu) expect(html).toContain(`href="${item.href}"`);
    expect((html.match(/<a /g) ?? []).length).toBe(6);
  });

  it("marca só a página atual com aria-current", () => {
    const html = renderToStaticMarkup(<MenuView caminho="/pareceres" />);
    expect((html.match(/aria-current="page"/g) ?? []).length).toBe(1);
    expect(html).toMatch(/aria-current="page"[^>]*>(?:(?!<\/a>).)*Pareceres/s);
  });

  it("esconde os ícones dos leitores de tela", () => {
    expect(renderToStaticMarkup(<MenuView caminho="/" />)).toContain('aria-hidden="true"');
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
    expect(html).toContain('<th scope="row">A</th>');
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
