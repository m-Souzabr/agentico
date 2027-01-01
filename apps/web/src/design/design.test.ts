import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { contraste } from "./contraste";
import { formatarVariacao } from "./moeda";
import { itemAtual, itensMenu } from "./menu";
import { paresDeTexto, temas } from "./tokens";

describe("contraste", () => {
  it("calcula os extremos de referência", () => {
    expect(contraste("#000000", "#FFFFFF")).toBeCloseTo(21, 0);
    expect(contraste("#FFFFFF", "#FFFFFF")).toBe(1);
  });

  describe.each(Object.entries(temas))("tema %s", (_tema, cores) => {
    it.each(paresDeTexto)("%s passa de 4,5:1", (_nome, texto, fundo) => {
      expect(contraste(cores[texto], cores[fundo])).toBeGreaterThanOrEqual(4.5);
    });
  });

  it("o CSS usa os mesmos valores dos tokens", () => {
    const css = readFileSync("src/estilo.css", "utf8");
    const bloco = (inicio: string) => css.slice(css.indexOf(inicio), css.indexOf("\n}", css.indexOf(inicio)));
    const declaradas = (texto: string) => Object.fromEntries([...texto.matchAll(/--([\w-]+): (#[0-9a-f]{6});/g)].map((m) => [m[1], m[2]!.toUpperCase()]));
    const claro = { ...declaradas(bloco("/* Marca")), ...declaradas(bloco("/* Tema claro")) };
    expect(claro).toMatchObject(temas.claro);
    expect({ ...claro, ...declaradas(bloco("/* Tema escuro")) }).toMatchObject(temas.escuro);
  });
});

describe("menu", () => {
  it("agrupa as páginas por tarefa, sem endereço repetido", () => {
    expect(itensMenu.map((i) => i.rotulo)).toEqual(["Carteira", "Tarefas", "Notícias", "Clientes", "Importar do Domínio", "Assistente", "Workflows", "Pareceres"]);
    expect(new Set(itensMenu.map((i) => i.href)).size).toBe(8);
  });

  it("destaca a página atual, inclusive em subpáginas", () => {
    expect(itemAtual("/")?.rotulo).toBe("Carteira");
    expect(itemAtual("/clientes")?.rotulo).toBe("Clientes");
    expect(itemAtual("/clientes/abc-123")?.rotulo).toBe("Clientes");
    expect(itemAtual("/pareceres")?.rotulo).toBe("Pareceres");
    expect(itemAtual("/clientes/importar")?.rotulo).toBe("Importar do Domínio");
  });

  it("não confunde a Carteira com as outras nem marca endereço desconhecido", () => {
    expect(itemAtual("/clientes-antigos")).toBeUndefined();
    expect(itemAtual("/design")).toBeUndefined();
  });
});

describe("moeda", () => {
  it("mostra sinal e milhar em português", () => {
    expect(formatarVariacao(14200)).toBe("+R$ 14.200");
    expect(formatarVariacao(-17250)).toBe("−R$ 17.250");
    expect(formatarVariacao(0)).toBe("R$ 0");
  });
});
