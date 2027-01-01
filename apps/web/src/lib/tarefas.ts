export type Tarefa = {
  id: string;
  cliente_id: string | null;
  cliente_nome: string | null;
  tipo: "documento" | "inconsistencia" | "adequacao" | "legislacao" | "outra";
  titulo: string;
  detalhe: string;
  prazo: string | null;
  estado: "aberta" | "concluida" | "dispensada";
  atrasada: boolean;
  automatica: boolean;
  encerrada_em: string | null;
  encerrada_por: string | null;
};

export type Orientacao = { id: string; texto: string; origem: "contador" | "assistente" | "plano"; autor: string | null; criado_em: string };

export const TIPOS_DE_TAREFA: Record<Tarefa["tipo"], string> = {
  documento: "Documento a pedir",
  inconsistencia: "Inconsistência",
  adequacao: "Adequação",
  legislacao: "Legislação",
  outra: "Outra",
};

export const ORIGENS: Record<Orientacao["origem"], string> = { contador: "Escrita pelo contador", assistente: "Partiu do assistente", plano: "Comunicado do plano de ação" };

export const FILTROS_DE_TAREFA = [
  { id: "abertas", rotulo: "Abertas" },
  { id: "atrasadas", rotulo: "Atrasadas" },
  { id: "documento", rotulo: "Documentos" },
  { id: "inconsistencia", rotulo: "Inconsistências" },
  { id: "legislacao", rotulo: "Legislação" },
  { id: "encerradas", rotulo: "Encerradas" },
] as const;

export type FiltroDeTarefa = (typeof FILTROS_DE_TAREFA)[number]["id"];

export function tarefaCombina(t: Tarefa, filtro: FiltroDeTarefa): boolean {
  if (filtro === "encerradas") return t.estado !== "aberta";
  if (t.estado !== "aberta") return false;
  if (filtro === "abertas") return true;
  return filtro === "atrasadas" ? t.atrasada : t.tipo === filtro;
}

export const filtroDeTarefa = (valor: string | null): FiltroDeTarefa => FILTROS_DE_TAREFA.find((f) => f.id === valor)?.id ?? "abertas";

/** Mensagem pronta para o contador enviar. O app não envia nada. Null quando não há o que pedir. */
export function pedidoDeDocumentos(nome: string, tarefas: readonly Tarefa[]): string | null {
  const faltam = tarefas.filter((t) => t.tipo === "documento" && t.estado === "aberta");
  if (faltam.length === 0) return null;
  const lista = faltam.map((t) => `- ${t.titulo.replace(/^Pedir (o |a |os |as )?/, "")}`).join("\n");
  return `Olá, equipe da ${nome}.\n\nPara analisar o efeito da reforma tributária na sua empresa, precisamos de:\n${lista}\n\nPode responder a esta mensagem com os arquivos. Obrigado!`;
}
