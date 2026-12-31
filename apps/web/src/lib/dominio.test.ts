import { describe, expect, it } from "vitest";
import { dataEHora, frasesDaImportacao, mesAtual, mesValido, resumoDaSituacao, resumoDoEnvio, type SituacaoDominio } from "./dominio";

const situacao = (lidos: boolean[], ultima: string | null = null): SituacaoDominio => ({
  competencia: "2027-03-01",
  ultima_importacao: ultima,
  relatorios: lidos.map((lido, i) => ({ tipo: `t${i}`, titulo: `R${i}`, lido, arquivo: null, importado_em: null })),
});

describe("domínio", () => {
  it("resume o que falta, no singular e no plural", () => {
    expect(resumoDaSituacao(situacao([true, true, true]))).toBe("Os três relatórios do mês foram lidos");
    expect(resumoDaSituacao(situacao([true, false, true]))).toBe("Falta 1 relatório neste mês");
    expect(resumoDaSituacao(situacao([false, false, true]))).toBe("Faltam 2 relatórios neste mês");
  });
  it("mostra a data da última importação em horário de Brasília", () => {
    expect(frasesDaImportacao(situacao([], null))).toBe("Nenhum relatório importado ainda");
    expect(dataEHora("2027-03-10T18:30:00Z")).toBe("10/03/2027 15:30");
    expect(frasesDaImportacao(situacao([], "2027-03-10T18:30:00Z"))).toBe("Última importação: 10/03/2027 15:30");
  });
  it("mês: valor do campo e mês atual", () => {
    expect(mesAtual(new Date(2027, 2, 5))).toBe("2027-03");
    expect(mesValido("2027-03")).toBe(true);
    expect(["", "2027-13", "2027-3", "março"].some(mesValido)).toBe(false);
  });
  it("resume o envio sem esconder o motivo", () => {
    const base = { arquivo: "bal.xlsx", tipo: "balancete", conferencias: [], erros: [] };
    expect(resumoDoEnvio({ ...base, lido: true, linhas: 1 })).toBe("bal.xlsx: lido, 1 linha");
    expect(resumoDoEnvio({ ...base, lido: true, linhas: 12 })).toBe("bal.xlsx: lido, 12 linhas");
    expect(resumoDoEnvio({ ...base, lido: false, motivo: "O app ainda não lê PDF." })).toBe("bal.xlsx: não foi lido. O app ainda não lê PDF.");
  });
});
