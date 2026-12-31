import { emReais } from "./importarClientes";
import type { Andamento, PerguntaDoAndamento } from "./workflows";

export type SituacaoDoCliente = "ganha" | "perde" | "decidir" | "sem_mudanca" | "sem_estimativa" | "falhou";

export type Impacto = {
  cliente_id: string;
  nome: string;
  regime: string | null;
  situacao: SituacaoDoCliente;
  motivo: string;
  valor: string | null;
  prazo: string | null;
  confianca: "alta" | "media" | "baixa" | null;
  ressalvas: string[];
  memoria: { descricao: string; formula: string; valor: string }[];
};

export type ResultadoDoImpacto = { periodo: string; prazo_da_opcao: string | null; clientes: Impacto[] };

export type Prioridades = {
  andamento_id: string;
  aprovado_em: string;
  periodo: string;
  clientes: Pick<Impacto, "cliente_id" | "situacao" | "valor" | "prazo" | "motivo">[];
};

export const SITUACOES_DO_CLIENTE: Record<SituacaoDoCliente, { rotulo: string; tom: "ok" | "revisar" | "vencido" | "antigo" }> = {
  ganha: { rotulo: "Ganha", tom: "ok" },
  perde: { rotulo: "Perde", tom: "vencido" },
  decidir: { rotulo: "Precisa decidir", tom: "revisar" },
  sem_mudanca: { rotulo: "Sem mudança", tom: "antigo" },
  sem_estimativa: { rotulo: "Sem estimativa", tom: "antigo" },
  falhou: { rotulo: "Falhou", tom: "vencido" },
};

export const CONFIANCAS = { alta: "Alta", media: "Média", baixa: "Baixa" } as const;

export const COMPRADORES: Record<string, string> = { empresas: "Empresas", consumidores: "Consumidores", meio_a_meio: "Meio a meio", nao_sei: "Não sei" };

export const etapaDe = (a: Andamento, numero: number) => a.etapas[numero - 1]!;

/** O impacto só vale enquanto a etapa 3 está concluída: uma resposta nova pede outro cálculo. */
export function impactoDe(a: Andamento): ResultadoDoImpacto | null {
  const e = etapaDe(a, 3);
  return e.estado === "concluida" ? (e.resultado as unknown as ResultadoDoImpacto) : null;
}

/** A ordem da pessoa, se ela mudou; se não, a sugerida. */
export function ordemDe(a: Andamento): Impacto[] {
  const sugerida = impactoDe(a)?.clientes ?? [];
  const minha = etapaDe(a, 4).resultado.ordem as string[] | undefined;
  if (!minha) return sugerida;
  const porId = new Map(sugerida.map((c) => [c.cliente_id, c]));
  return minha.flatMap((id) => porId.get(id) ?? []);
}

/** Troca de lugar com o vizinho; nas pontas, nada muda. */
export function mover(ids: readonly string[], i: number, passo: 1 | -1): string[] {
  const j = i + passo;
  const nova = [...ids];
  if (j < 0 || j >= nova.length) return nova;
  [nova[i], nova[j]] = [nova[j]!, nova[i]!];
  return nova;
}

/** A etapa em que a tela abre: a primeira que ainda pede alguma coisa. */
export const etapaAtual = (a: Andamento) => a.etapas.find((e) => e.estado !== "concluida")?.numero ?? 4;

export const abertas = (a: Andamento): PerguntaDoAndamento[] => a.perguntas.filter((p) => p.resposta === null);

export function tituloDasPerguntas(faltam: number): string {
  if (faltam === 0) return "Dados completos";
  return faltam === 1 ? "Falta 1 resposta" : `Faltam ${faltam} respostas`;
}

/** "+R$ 1.200,00", "-R$ 300,00". Sem estimativa não vira zero. */
export function valorComSinal(valor: string | null): string {
  if (valor === null) return "Sem estimativa";
  return (Number(valor) > 0 ? "+" : "") + emReais(valor);
}

export function prazoPorExtenso(c: Pick<Impacto, "prazo">): string {
  if (!c.prazo) return "Prazo da opção não cadastrado";
  const [ano, mes, dia] = c.prazo.split("-");
  return `${dia}/${mes}/${ano}`;
}

/** Os números da memória vêm com todas as casas da conta: "0.11000000" -> "0,11", "12345.678" -> "12.345,68". */
export const numerosLegiveis = (texto: string) =>
  texto.replace(/\d+(\.\d+)?/g, (n) => new Intl.NumberFormat("pt-BR", { maximumFractionDigits: Number(n) < 1 ? 6 : 2 }).format(Number(n)));

export const maiorValor = (clientes: readonly Pick<Impacto, "valor">[]) => Math.max(1, ...clientes.map((c) => Math.abs(Number(c.valor ?? 0))));

/** Põe a carteira na ordem aprovada; quem entrou depois fica no fim. */
export function naOrdem<T extends { id: string }>(clientes: readonly T[], p: Prioridades | null): T[] {
  if (!p) return [...clientes];
  const posicao = new Map(p.clientes.map((c, i) => [c.cliente_id, i]));
  return [...clientes].sort((x, y) => (posicao.get(x.id) ?? Infinity) - (posicao.get(y.id) ?? Infinity) || 0);
}
