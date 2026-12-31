export type EtapaDoCatalogo = { numero: number; titulo: string; quem: "agente" | "contador" };
export type WorkflowDoCatalogo = { id: string; titulo: string; descricao: string; por_cliente: boolean; etapas: EtapaDoCatalogo[] };

export type Situacao = "em_andamento" | "aguardando_aprovacao" | "aprovado";

export type ResumoDeAndamento = {
  id: string;
  workflow: string;
  titulo: string;
  cliente_id: string | null;
  cliente_nome: string | null;
  estado: string;
  situacao: Situacao;
  etapa_atual: number;
  etapa_titulo: string;
  atualizado_em: string;
};

export type Listagem = { catalogo: WorkflowDoCatalogo[]; andamentos: ResumoDeAndamento[] };

export type EstadoDaEtapa = "pendente" | "em_execucao" | "aguardando_dados" | "concluida" | "falhou" | "indisponivel";

export type ArquivoUsado = { id?: string; nome: string; tipo?: string; competencia?: string };
export type RegraUsada = { tributo: string; chave: string; versao: string };

export type EtapaDoAndamento = {
  numero: number;
  titulo: string;
  quem: "agente" | "contador";
  aprovacao: boolean;
  estado: EstadoDaEtapa;
  resultado: { pendencias?: string[] } & Record<string, unknown>;
  arquivos: ArquivoUsado[];
  regras: RegraUsada[];
  erro: string | null;
  nota: string | null;
  concluida_em: string | null;
  concluida_por: string | null;
  entra_com: string;
};

export type PerguntaDoAndamento = {
  chave: string;
  rotulo: string;
  formato: "texto" | "regime" | "mes" | "data" | "comprador";
  resposta: string | null;
  respondida_por: string | null;
  respondida_em: string | null;
};

export type DecisaoRegistrada = { decisao: "aprovado" | "devolvido" | "desfeito" | "invalidado"; usuario: string; comentario: string; versao_premissas: number; criado_em: string };

export type Andamento = {
  id: string;
  workflow: string;
  titulo: string;
  cliente_id: string | null;
  cliente_nome: string | null;
  estado: "em_andamento" | "aprovado";
  situacao: Situacao;
  versao_premissas: number;
  premissas: Record<string, string>;
  anotacoes: string;
  atualizado_em: string;
  etapas: EtapaDoAndamento[];
  perguntas: PerguntaDoAndamento[];
  decisoes: DecisaoRegistrada[];
  motivos_bloqueio: string[];
  pode_aprovar: boolean;
};

export const SITUACOES: Record<Situacao, { rotulo: string; tom: "ok" | "revisar" | "antigo" }> = {
  em_andamento: { rotulo: "Em andamento", tom: "antigo" },
  aguardando_aprovacao: { rotulo: "Aguarda aprovação", tom: "revisar" },
  aprovado: { rotulo: "Aprovado", tom: "ok" },
};

export const ESTADOS_DA_ETAPA: Record<EstadoDaEtapa, string> = {
  pendente: "Pendente",
  em_execucao: "Rodando",
  aguardando_dados: "Aguardando dados",
  concluida: "Concluída",
  falhou: "Falhou",
  indisponivel: "Ainda não disponível",
};

export const QUEM: Record<"agente" | "contador", string> = { agente: "Trabalho do agente", contador: "Decisão do contador" };

export const DECISOES: Record<DecisaoRegistrada["decisao"], string> = {
  aprovado: "Aprovado",
  devolvido: "Devolvido para ajuste",
  desfeito: "Aprovação desfeita",
  invalidado: "Aprovação perdida por mudança de premissa",
};

/** O agente trabalha em segundo plano: enquanto alguma etapa roda, a tela pergunta de novo. */
export const algumaRodando = (a: Pick<Andamento, "etapas">) => a.etapas.some((e) => e.estado === "em_execucao");

/** A etapa do agente que o usuário pode mandar rodar agora: a anterior precisa estar concluída. */
export function podeExecutar(a: Andamento, e: EtapaDoAndamento): boolean {
  if (e.quem !== "agente" || a.estado === "aprovado" || e.estado === "em_execucao") return false;
  const anterior = a.etapas[e.numero - 2];
  return !anterior || anterior.estado === "concluida";
}

/** A etapa de decisão do contador (antes da aprovação) que pode ser marcada como conferida. */
export function podeConcluir(a: Andamento, e: EtapaDoAndamento): boolean {
  if (e.quem !== "contador" || e.aprovacao || a.estado === "aprovado" || e.estado === "concluida") return false;
  return a.etapas[e.numero - 2]?.estado === "concluida";
}

export function rotuloDoBotaoExecutar(e: EtapaDoAndamento): string {
  if (e.estado === "concluida") return "Executar de novo";
  if (e.estado === "pendente" || e.estado === "indisponivel") return "Executar";
  return "Tentar de novo";
}

const DIA_E_HORA = new Intl.DateTimeFormat("pt-BR", { timeZone: "America/Sao_Paulo", dateStyle: "long", timeStyle: "short" });

/** "29 de dezembro de 2026 às 14:45", no horário de Brasília. */
export const dataEHora = (iso: string) => DIA_E_HORA.format(new Date(iso));
