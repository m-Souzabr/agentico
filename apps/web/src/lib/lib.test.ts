import { describe, expect, it } from "vitest";
import { erroDoCnpj, formatarCnpj, normalizarCnpj } from "./cnpj";
import { contarFaltando, nomeDoPeriodo, resumoDaCarteira, tamanhoLegivel, type Cliente } from "./clientes";

const cli = (o: Partial<Cliente> = {}): Cliente => ({
  id: "1", nome: "A", cnpj: null, regime: null, n_documentos: 0, ultima_competencia: null,
  tem_balancete: false, tem_xml: false, dados_faltando: true, proximo_passo: "Enviar o balancete", ...o,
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
