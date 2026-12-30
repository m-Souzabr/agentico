import { describe, expect, it } from "vitest";
import { contraste } from "./contraste";
import { formatarVariacao } from "./moeda";
import { itemAtual, itensMenu } from "./menu";
import { cores, paresDeTexto } from "./tokens";

describe("contraste", () => {
  it("calcula os extremos de referência", () => {
    expect(contraste("#000000", "#FFFFFF")).toBeCloseTo(21, 0);
    expect(contraste("#FFFFFF", "#FFFFFF")).toBe(1);
  });

  it.each(paresDeTexto)("%s passa de 4,5:1", (_nome, texto, fundo) => {
    expect(contraste(cores[texto], cores[fundo])).toBeGreaterThanOrEqual(4.5);
  });
});

describe("menu", () => {
  it("tem as seis páginas do protótipo, na ordem", () => {
    expect(itensMenu.map((i) => i.rotulo)).toEqual(["Carteira", "Notícias", "Workflows", "Clientes", "Pareceres", "Domínio"]);
    expect(new Set(itensMenu.map((i) => i.href)).size).toBe(6);
  });

  it("destaca a página atual, inclusive em subpáginas", () => {
    expect(itemAtual("/")?.rotulo).toBe("Carteira");
    expect(itemAtual("/clientes")?.rotulo).toBe("Clientes");
    expect(itemAtual("/clientes/abc-123")?.rotulo).toBe("Clientes");
    expect(itemAtual("/pareceres")?.rotulo).toBe("Pareceres");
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
