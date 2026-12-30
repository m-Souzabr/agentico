import { describe, expect, it } from "vitest";
import { barrasDoResultado, dataPorExtenso, lerParecer, percentualDaValidade, rotuloDaRegra, situacaoDoParecer, textoDaValidade, valorMonetario } from "./pareceres";

const MD = `---
cliente: 0042
---
# IBS e CBS dentro ou fora do DAS

## Conclusão
Fora do DAS sobram R$ 14.200 a mais
no semestre.

## Premissas
- Receita no semestre: R$ 1.200.000
- Repasse do imposto ao preço: 60%

## Resultado
- Sobra dentro do DAS: R$ 215.000
- Sobra fora do DAS: R$ 229.200
- Custo líquido do cliente PJ: R$ 90,00 dentro, R$ 88,50 fora

## Quando rever
- Repasse abaixo de 15%
- Mudança na alíquota de referência
`;

describe("lerParecer", () => {
  const l = lerParecer(MD);
  it("separa conclusão (em uma linha), premissas, resultado e condições", () => {
    expect(l.conclusao).toBe("Fora do DAS sobram R$ 14.200 a mais no semestre.");
    expect(l.premissas).toEqual([
      { rotulo: "Receita no semestre", valor: "R$ 1.200.000" },
      { rotulo: "Repasse do imposto ao preço", valor: "60%" },
    ]);
    expect(l.resultado).toHaveLength(3);
    expect(l.condicoes).toEqual(["Repasse abaixo de 15%", "Mudança na alíquota de referência"]);
    expect(l.temEstrutura).toBe(true);
  });
  it("texto livre sem blocos não é estruturado e não quebra", () => {
    const livre = lerParecer("Só um parágrafo, sem títulos.");
    expect(livre.temEstrutura).toBe(false);
    expect(livre.conclusao).toBeNull();
    expect(lerParecer("").temEstrutura).toBe(false);
  });
  it("não interpreta HTML nem markdown: devolve o texto como está", () => {
    const l2 = lerParecer("## Conclusão\n<script>alert(1)</script> **x**");
    expect(l2.conclusao).toBe("<script>alert(1)</script> **x**");
  });
});

describe("valores e barras", () => {
  it.each([
    ["R$ 14.200", 14200],
    ["−R$ 17.250", -17250],
    ["-R$ 4.500,50", -4500.5],
    ["R$ 90,5", 90.5],
    ["R$ 215000", 215000],
  ])("lê %s", (t, n) => expect(valorMonetario(t)).toBe(n));
  it.each(["60%", "R$ 90,00 dentro, R$ 88,50 fora", "cerca de R$ 10", "", "R$ 1.20"])("recusa %s", (t) => expect(valorMonetario(t)).toBeNull());

  it("barras só com valores puros, na escala do maior, com o texto original", () => {
    const b = barrasDoResultado(lerParecer(MD).resultado);
    expect(b.map((x) => x.rotulo)).toEqual(["Sobra dentro do DAS", "Sobra fora do DAS"]);
    expect(b[1]!.fracao).toBe(1);
    expect(b[0]!.fracao).toBeCloseTo(215000 / 229200);
    expect(b[0]!.texto).toBe("R$ 215.000");
  });
  it("com menos de dois valores não desenha gráfico", () => {
    expect(barrasDoResultado([{ rotulo: "a", valor: "R$ 1" }])).toEqual([]);
  });
});

describe("datas e validade", () => {
  it("por extenso, com 1º", () => {
    expect(dataPorExtenso("2027-09-01")).toBe("1º de setembro de 2027");
    expect(dataPorExtenso("2027-03-08")).toBe("8 de março de 2027");
    expect(dataPorExtenso("2027-03-09T01:30:00+00:00")).toBe("8 de março de 2027"); // ainda dia 8 em São Paulo
  });
  it("percentual da validade vai de 0 a 100", () => {
    const a = "2027-03-08T12:00:00-03:00";
    expect(percentualDaValidade(a, "2027-09-01", new Date("2027-03-08T12:00:00-03:00"))).toBe(0);
    expect(percentualDaValidade(a, "2027-09-01", new Date("2028-01-01T00:00:00-03:00"))).toBe(100);
    const meio = percentualDaValidade(a, "2027-09-01", new Date("2027-06-04T12:00:00-03:00"))!;
    expect(meio).toBeGreaterThan(40);
    expect(meio).toBeLessThan(60);
    expect(percentualDaValidade(a, null, new Date())).toBeNull();
  });
  it("situação e texto de validade", () => {
    expect(situacaoDoParecer({ estado: "revisar", vencido: true }).tom).toBe("revisar");
    expect(situacaoDoParecer({ estado: "aprovado", vencido: true }).rotulo).toBe("Vencido");
    expect(situacaoDoParecer({ estado: "aprovado", vencido: false }).tom).toBe("ok");
    expect(textoDaValidade("2027-09-01", false)).toContain("Revisar em 1º de setembro de 2027");
    expect(textoDaValidade("2027-09-01", true)).toContain("Venceu em");
    expect(textoDaValidade(null, false)).toBe("Sem data de validade definida.");
  });
});

describe("rotuloDaRegra", () => {
  it("mostra tributo, chave e a data da revisão", () => {
    expect(rotuloDaRegra({ tributo: "CBS", chave: "aliquota", versao: "abc@2026-12-30T09:42:23.499040-06:00" })).toBe("CBS · aliquota (revisão em 30 de dezembro de 2026)");
    expect(rotuloDaRegra({ tributo: "CBS", chave: "aliquota", versao: "abc@sem-revisao" })).toBe("CBS · aliquota");
  });
});
