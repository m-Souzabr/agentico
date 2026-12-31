export type Formato = "Excel" | "PDF" | "Texto";

export type RelatorioSituacao = {
  tipo: string;
  titulo: string;
  lido: boolean;
  arquivo: string | null;
  importado_em: string | null;
};

export type SituacaoDominio = {
  competencia: string;
  relatorios: RelatorioSituacao[];
  ultima_importacao: string | null;
};

export type Conferencia = { id: string; ok: boolean; texto: string };
export type ErroDeLinha = { linha: number; motivo: string };

export type ResultadoDoEnvio = {
  arquivo: string;
  tipo: string;
  lido: boolean;
  motivo?: string;
  linhas?: number;
  conferencias: Conferencia[];
  erros: ErroDeLinha[];
};

/** O que o contador faz no Domínio para salvar cada relatório. O app só lê o arquivo. */
export const INSTRUCOES: Record<Formato, { passos: string[]; aviso?: string }> = {
  Excel: { passos: ["Abra o relatório no Domínio.", "Clique em Salvar como Excel.", "Salve em .xls ou .xlsx. No balancete, marque antes Classificação e Desconsiderar zeramento."] },
  PDF: {
    passos: ["Abra o relatório no Domínio.", "Clique em Salvar em PDF.", "Escolha a pasta e salve."],
    aviso: "Em PDF, o app lê só o balancete. Salve o razão e o plano de contas em Excel ou texto.",
  },
  Texto: { passos: ["Abra o relatório no Domínio.", "Clique em Salvar e escolha a pasta.", "Em Tipo, selecione texto e salve."] },
};

export const FORMATOS = Object.keys(INSTRUCOES) as Formato[];

export const CONFERENCIAS_AUTOMATICAS = [
  "A empresa do relatório é a do cliente (pelo CNPJ)",
  "O período é o mês escolhido",
  "Débito e crédito batem",
  "Cada linha tem valores válidos, e o app aponta as que não têm",
];

export const AVISO_DE_ACESSO = "A troca é por arquivo. O app não entra no Domínio, não guarda a sua senha e não grava nada lá.";

/** "2027-03" do mês de hoje (no fuso do navegador). */
export function mesAtual(hoje: Date = new Date()): string {
  return `${hoje.getFullYear()}-${String(hoje.getMonth() + 1).padStart(2, "0")}`;
}

export const mesValido = (mes: string) => /^\d{4}-(0[1-9]|1[0-2])$/.test(mes);

/** "2027-03-10T15:30:00-03:00" -> "10/03/2027 15:30" (horário de Brasília). */
export function dataEHora(iso: string): string {
  const partes = new Intl.DateTimeFormat("pt-BR", {
    timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false,
  }).formatToParts(new Date(iso));
  const p = Object.fromEntries(partes.map((x) => [x.type, x.value]));
  return `${p.day}/${p.month}/${p.year} ${p.hour}:${p.minute}`;
}

export const quantosFaltam = (s: SituacaoDominio) => s.relatorios.filter((r) => !r.lido).length;

export function resumoDaSituacao(s: SituacaoDominio): string {
  const falta = quantosFaltam(s);
  if (falta === 0) return "Os três relatórios do mês foram lidos";
  return `${falta === 1 ? "Falta 1 relatório" : `Faltam ${falta} relatórios`} neste mês`;
}

export function frasesDaImportacao(s: SituacaoDominio): string {
  return s.ultima_importacao ? `Última importação: ${dataEHora(s.ultima_importacao)}` : "Nenhum relatório importado ainda";
}

/** Frase do resultado de um envio. O motivo do servidor já vem em português e explica o que corrigir. */
export function resumoDoEnvio(r: ResultadoDoEnvio): string {
  if (r.lido) return `${r.arquivo}: lido, ${r.linhas ?? 0} ${r.linhas === 1 ? "linha" : "linhas"}`;
  return `${r.arquivo}: não foi lido. ${r.motivo ?? ""}`.trim();
}
