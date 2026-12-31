import { describe, expect, it } from "vitest";
import { cursorNaMascara, erroDoCnpj, formatarCnpj, mascararCnpj, normalizarCnpj } from "./cnpj";
import { contarFaltando, nomeDoPeriodo, resumoDaCarteira, tamanhoLegivel, type Cliente } from "./clientes";

const cli = (o: Partial<Cliente> = {}): Cliente => ({
  id: "1", nome: "A", cnpj: null, regime: null, n_documentos: 0, ultima_competencia: null,
  tem_balancete: false, tem_xml: false, dados_faltando: true, sem_estimativa: true, proximo_passo: "Enviar o balancete", ...o,
});

describe("máscara do CNPJ", () => {
  it.each([
    ["", ""], ["11", "11"], ["112", "11.2"], ["11222333", "11.222.333"], ["112223330", "11.222.333/0"],
    ["11222333000181", "11.222.333/0001-81"], [" 11.222.333/0001-81 ", "11.222.333/0001-81"],
    ["12abc34501de35", "12.ABC.345/01DE-35"], ["112223330001819999", "11.222.333/0001-81"], ["112223330001x8", "11.222.333/0001-8"],
  ])("%s vira %s", (digitado, esperado) => {
    expect(mascararCnpj(digitado)).toBe(esperado);
  });

  it("o cursor fica depois do mesmo caractere", () => {
    expect(cursorNaMascara("11.222.333", 3)).toBe(4);
    expect(cursorNaMascara("11.222.333", 8)).toBe(10);
    expect(cursorNaMascara("11.222", 0)).toBe(0);
  });
});

describe("CNPJ (mesmos casos do servidor)", () => {
  it.each(["11.222.333/0001-81", "11222333000181", "12.ABC.345/01DE-35", "12abc34501de35"])("aceita %s", (c) => {
    expect(erroDoCnpj(c)).toBeNull();
  });
  it.each(["11.222.333/0001-82", "12.ABC.345/01DE-36", "00000000000000", "123", "12.ABC.345/01DE-3X", ""])("recusa %s", (c) => {
    expect(erroDoCnpj(c)).not.toBeNull();
  });
  it("normaliza e formata", () => {
    expect(normalizarCnpj(" 12.abc.345/01de-35 ")).toBe("12ABC34501DE35");
    expect(formatarCnpj("12ABC34501DE35")).toBe("12.ABC.345/01DE-35");
  });
});

describe("carteira", () => {
  it("vazia orienta, sem inventar número", () => {
    expect(resumoDaCarteira([])).toBe("Sua carteira ainda está vazia");
  });
  it("conta clientes e dados faltando, no singular e no plural", () => {
    expect(resumoDaCarteira([cli()])).toBe("1 cliente na carteira. 1 precisa de dados para a análise");
    expect(resumoDaCarteira([cli(), cli({ id: "2" })])).toBe("2 clientes na carteira. 2 precisam de dados para a análise");
    expect(resumoDaCarteira([cli({ dados_faltando: false })])).toBe("1 cliente na carteira, todos com os dados necessários");
    expect(contarFaltando([cli(), cli({ dados_faltando: false })])).toBe(1);
  });
});

describe("formatos", () => {
  it("período e tamanho em português", () => {
    expect(nomeDoPeriodo("2027-03-01")).toBe("março de 2027");
    expect(nomeDoPeriodo("2026-12-01")).toBe("dezembro de 2026");
    expect(tamanhoLegivel(900)).toBe("900 B");
    expect(tamanhoLegivel(2048)).toBe("2 KB");
    expect(tamanhoLegivel(1.5 * 1024 * 1024)).toBe("1,5 MB");
  });
});

import { descricaoDaDuplicada, resumoDaImportacao, totalDeDivergencias, type Relatorio } from "./importacao";

const vazio: Relatorio = { notas_importadas: [], duplicadas: [], invalidas: [], sped: [] };
const nota = { arquivo: "a.xml", chave: "k", numero: "1", itens: 1, divergencias: [] as string[], situacao: "autorizada" };

describe("importação", () => {
  it("resume sem esconder recusas e repetições", () => {
    expect(resumoDaImportacao(vazio)).toBe("Nenhum arquivo processado");
    const r: Relatorio = {
      ...vazio,
      notas_importadas: [nota, { ...nota, arquivo: "b.xml" }],
      duplicadas: [{ arquivo: "c.xml", referencia: "k", igual_a: "a.xml", conteudo_identico: true, ja_importada: false }],
      invalidas: [{ arquivo: "d.xml", motivo: "x" }],
    };
    expect(resumoDaImportacao(r)).toBe("2 notas importadas, 1 arquivo repetido, 1 arquivo recusado");
    expect(resumoDaImportacao({ ...vazio, notas_importadas: [nota] })).toBe("1 nota importada");
  });
  it("explica cada tipo de duplicada, destacando conteúdo diferente", () => {
    const base = { arquivo: "c.xml", referencia: "k", igual_a: "a.xml" };
    expect(descricaoDaDuplicada({ ...base, conteudo_identico: false, ja_importada: true })).toBe("Já importada antes");
    expect(descricaoDaDuplicada({ ...base, conteudo_identico: true, ja_importada: false })).toBe("Mesmo arquivo que a.xml");
    expect(descricaoDaDuplicada({ ...base, conteudo_identico: false, ja_importada: false })).toContain("conteúdo diferente");
  });
  it("soma as divergências de notas e SPED", () => {
    const r: Relatorio = {
      ...vazio,
      notas_importadas: [{ ...nota, divergencias: ["a", "b"] }],
      sped: [{ arquivo: "e.txt", periodo: "03/2027", documentos: 1, itens: 1, divergencias: ["c"], avisos: [] }],
    };
    expect(totalDeDivergencias(r)).toBe(3);
  });
});
