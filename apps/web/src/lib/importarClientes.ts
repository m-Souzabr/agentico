export type Resposta = "venda" | "outra_receita";
export type Duvida = { codigo: string; nome: string; valor: string; resposta: Resposta | null };
export type Campo = "receita" | "compras" | "folha";
export type Mes = {
  competencia: string;
  receita: string | null;
  compras: string | null;
  folha: string | null;
  fecha: boolean | null;
  aproximados: Campo[];
  origens: Partial<Record<Campo, string>>;
  avisos: string[];
  duvidas: Duvida[];
};
export type Empresa = {
  id: string;
  cnpj: string;
  nome: string;
  regime: string | null;
  situacao: string;
  escolhida: boolean;
  ja_na_carteira: boolean;
  entrou_agora: boolean;
  cliente_id: string | null;
  tem_balancete: boolean;
  meses: Mes[];
};
export type ArquivoEnviado = { id: string; nome: string; tipo: "balancete" | "pgdas" | "faturamento"; competencia: string; empresa_id: string | null; empresa_no_arquivo: string };
export type Importacao = {
  id: string;
  estado: "aberta" | "adicionada" | "descartada";
  adicionada_em: string | null;
  empresas: Empresa[];
  arquivos: ArquivoEnviado[];
  pendencias: string[];
};
export type Situacao = { aberta: Importacao | null; ultima: Importacao | null };
export type RespostaDaApi = { importacao: Importacao; avisos?: string[]; recusados?: { arquivo: string; motivo: string }[] };

export const ETAPAS = [
  { nome: "Empresas", quem: "Decisão sua" },
  { nome: "Balancetes", quem: "Agente" },
  { nome: "Conferir", quem: "Decisão sua" },
  { nome: "Adicionar", quem: "Decisão sua" },
] as const;

export const RESPOSTAS: Record<Resposta, string> = { venda: "Venda", outra_receita: "Outra receita" };
export const TIPOS_DE_ARQUIVO: Record<ArquivoEnviado["tipo"], string> = { balancete: "Balancete", pgdas: "Extrato do PGDAS-D", faturamento: "Faturamento de 12 meses" };

const MAX_ARQUIVOS = 100;
const MAX_POR_ARQUIVO = 10 * 1024 * 1024;
const MAX_TOTAL = 100 * 1024 * 1024;

/** Confere os arquivos antes de enviar; o servidor confere de novo. */
export function erroDosArquivos(arquivos: readonly File[]): string | null {
  if (arquivos.length === 0) return "Escolha ao menos um arquivo";
  if (arquivos.length > MAX_ARQUIVOS) return `Envie até ${MAX_ARQUIVOS} arquivos por vez`;
  const grande = arquivos.find((a) => a.size > MAX_POR_ARQUIVO);
  if (grande) return `${grande.name} passa de 10 MB`;
  if (arquivos.reduce((n, a) => n + a.size, 0) > MAX_TOTAL) return "Os arquivos passam de 100 MB no total";
  return null;
}

const reais = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

/** Valor vindo do servidor como texto. Vazio é "não sei", nunca zero. */
export function emReais(valor: string | null): string {
  return valor === null ? "Não achei" : reais.format(Number(valor)).replace(/\u00a0/g, " ");
}

export const contar = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`;

export const escolhidas = (i: Importacao | null) => i?.empresas.filter((e) => e.escolhida) ?? [];

export function situacaoDoFechamento(m: Mes): string {
  if (m.fecha === null) return "Sem balancete neste mês";
  return m.fecha ? "Balancete fecha" : "Balancete não fecha";
}

/** Uma pergunta por conta, mesmo que ela apareça em vários meses. */
export function perguntas(empresas: readonly Empresa[]): { empresa: Empresa; duvida: Duvida; total: number }[] {
  return empresas.flatMap((empresa) => {
    const porConta = new Map<string, { empresa: Empresa; duvida: Duvida; total: number }>();
    for (const duvida of empresa.meses.flatMap((m) => m.duvidas)) {
      const chave = `${duvida.codigo}|${duvida.nome}`;
      const atual = porConta.get(chave) ?? { empresa, duvida, total: 0 };
      porConta.set(chave, { ...atual, total: atual.total + Number(duvida.valor) });
    }
    return [...porConta.values()];
  });
}

export function tituloDasEmpresas(i: Importacao | null): string {
  if (!i || i.empresas.length === 0) return "Traga a lista de empresas do Domínio";
  const novas = i.empresas.filter((e) => !e.ja_na_carteira).length;
  return `${contar(i.empresas.length, "empresa lida", "empresas lidas")}, ${contar(novas, "é nova", "são novas")}`;
}

/** O que falta para a simulação completa, no fim da importação. */
export function oQueFalta(empresas: readonly Empresa[]): string[] {
  const sem = empresas.filter((e) => !e.tem_balancete);
  const falta = sem.length ? [`O balancete de ${sem.map((e) => e.nome).join(", ")}. Sem ele, o cliente entra sem estimativa.`] : [];
  const semRegime = empresas.filter((e) => !e.regime);
  if (semRegime.length) falta.push(`O regime de ${semRegime.map((e) => e.nome).join(", ")}. Informe na etapa 1.`);
  return [...falta, "As notas em XML. Só elas mostram quem compra do cliente e quais compras dão crédito."];
}
