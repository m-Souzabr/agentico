export type Cliente = {
  id: string;
  nome: string;
  cnpj: string | null;
  regime: string | null;
  compradores?: string | null;
  n_documentos: number;
  ultima_competencia: string | null;
  tem_balancete: boolean;
  tem_xml: boolean;
  dados_faltando: boolean;
  sem_estimativa: boolean;
  proximo_passo: string;
};

export const REGIMES: Record<string, string> = { simples: "Simples Nacional", presumido: "Lucro Presumido", real: "Lucro Real" };

export const nomeDoRegime = (r: string | null) => (r ? (REGIMES[r] ?? r) : "Regime não informado");

export const situacao = (tem: boolean) => (tem ? "Recebido" : "Falta");

export function contarFaltando(clientes: readonly Cliente[]): number {
  return clientes.filter((c) => c.dados_faltando).length;
}

/** Frase do topo da Carteira. Sem o motor de cálculo ainda, só conta o que há; não inventa impacto. */
export function resumoDaCarteira(clientes: readonly Cliente[]): string {
  if (clientes.length === 0) return "Sua carteira ainda está vazia";
  const faltando = contarFaltando(clientes);
  const n = clientes.length;
  const base = `${n} ${n === 1 ? "cliente" : "clientes"} na carteira`;
  if (faltando === 0) return `${base}, todos com os dados necessários`;
  return `${base}. ${faltando} ${faltando === 1 ? "precisa" : "precisam"} de dados para a análise`;
}

/** "2027-03-01" -> "março de 2027" */
export const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];

export function nomeDoPeriodo(iso: string): string {
  const [ano, mes] = iso.split("-").map(Number) as [number, number];
  return `${MESES[mes - 1]} de ${ano}`;
}

export const TIPOS: Record<string, string> = { balancete: "Balancete", pgdas: "Extrato do PGDAS-D", faturamento: "Faturamento de 12 meses", xml: "XML das notas", sped: "SPED", razao: "Razão", plano: "Plano de contas", outro: "Outro" };

export function tamanhoLegivel(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1).replace(".", ",")} MB`;
}

export type GrupoDeDocumentos = { competencia: string; documentos: { id: string; nome: string; tipo: string; tamanho_bytes: number }[] };

export const LIMITE_ENVIO = 25 * 1024 * 1024;
export const LIMITE_IMPORTACAO = 100 * 1024 * 1024;
export const MAX_ARQUIVOS_IMPORTACAO = 200;
