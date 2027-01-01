/** Balancete, razão e plano de contas: o servidor lê e confere antes de guardar. */
export const RELATORIOS_DO_DOMINIO = ["balancete", "razao", "plano"];

export type Conferencia = { id: string; ok: boolean; texto: string };
export type ErroDeLinha = { linha: number; motivo: string };

export type ResultadoDoEnvio = {
  arquivo: string;
  tipo: string;
  lido: boolean;
  motivo?: string;
  /** O arquivo foi guardado, mas os números dele não entraram na análise. */
  aviso?: string | null;
  linhas?: number;
  conferencias: Conferencia[];
  erros: ErroDeLinha[];
};

/** O que o contador faz no Domínio para salvar os relatórios. O app só lê o arquivo. */
export const COMO_SALVAR = [
  "Excel (preferido): abra o relatório no Domínio e clique em Salvar como Excel. No balancete, marque antes Classificação e Desconsiderar zeramento.",
  "Texto: clique em Salvar e, em Tipo, escolha texto.",
  "PDF: o app lê só o balancete. Salve o razão e o plano de contas em Excel ou texto.",
];

export const AVISO_DE_ACESSO = "A troca é por arquivo. O app não entra no Domínio, não guarda a sua senha e não grava nada lá.";

/** Frase do resultado de um envio. O motivo do servidor já vem em português e explica o que corrigir. */
export function resumoDoEnvio(r: ResultadoDoEnvio): string {
  if (r.lido) return `${r.arquivo}: lido, ${r.linhas ?? 0} ${r.linhas === 1 ? "linha" : "linhas"}`;
  return `${r.arquivo}: não foi lido. ${r.motivo ?? ""}`.trim();
}
