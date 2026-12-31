import { formatarVariacao } from "@/design/moeda";

export type TipoDeMotivo = "atencao" | "impacto" | "preco" | "regime" | "revisao" | "dados";
export type Motivo = { tipo: TipoDeMotivo; texto: string };

/** Valores em reais chegam como texto, prontos do motor de cálculo. A tela só formata. */
export type Analise = {
  cliente_id: string;
  nome: string;
  regime: string | null;
  compradores: string | null;
  periodo: string;
  prazo: string | null;
  situacao: "ganha" | "perde" | "decidir" | "sem_mudanca" | "sem_estimativa";
  motivo: string;
  valor: string | null;
  confianca: "alta" | "media" | "baixa" | null;
  projecao: { mensal: string; anual: string; sobre_receita: string; reajuste: string } | null;
  resultado: { rotulo: string; valor: string }[];
  ressalvas: string[];
  memoria: { descricao: string; formula: string; valor: string }[];
  motivos: Motivo[];
};

export type AnaliseDaCarteira = {
  periodo: string;
  prazo_da_opcao: string | null;
  clientes: Analise[];
  totais: Record<TipoDeMotivo, number>;
};

export const MOTIVOS: Record<TipoDeMotivo, { filtro: string; rotulo: string; tom: "ok" | "revisar" | "vencido" | "antigo" }> = {
  atencao: { filtro: "Atenção agora", rotulo: "Atenção agora", tom: "vencido" },
  impacto: { filtro: "Mais impactados", rotulo: "Impacto alto", tom: "ok" },
  preco: { filtro: "Rever preço", rotulo: "Rever preço", tom: "revisar" },
  regime: { filtro: "Rever regime", rotulo: "Rever regime", tom: "revisar" },
  revisao: { filtro: "Revisão tributária", rotulo: "Revisão tributária", tom: "revisar" },
  dados: { filtro: "Faltam dados", rotulo: "Faltam dados", tom: "antigo" },
};

export const TIPOS_DE_MOTIVO = Object.keys(MOTIVOS) as TipoDeMotivo[];

export const CONFIANCA = { alta: "Confiança alta", media: "Confiança média", baixa: "Confiança baixa" } as const;

export const COMPRADORES: Record<string, string> = { empresas: "Quase só empresas", meio_a_meio: "Metade empresas, metade consumidores", consumidores: "Quase só consumidores" };

/** Valor sem o sinal de mais: "R$ 8.100", "−R$ 950". */
export const reais = (valor: string) => formatarVariacao(Number(valor)).replace(/^\+/, "");

/** O efeito com sinal. No Simples, "sem mudança" não tem valor a mostrar. */
export function textoDoValor(a: Pick<Analise, "valor" | "situacao">): string {
  if (a.valor === null) return "Sem estimativa";
  if (a.situacao === "sem_mudanca") return "Sem mudança";
  return formatarVariacao(Number(a.valor));
}

export function tituloDaCarteira(c: AnaliseDaCarteira): string | null {
  const n = c.totais.atencao;
  if (n > 0) return `${n} ${n === 1 ? "cliente pede" : "clientes pedem"} atenção agora`;
  const com = c.clientes.filter((x) => x.valor !== null && Number(x.valor) !== 0).length;
  return com > 0 ? `A reforma muda a conta de ${com} ${com === 1 ? "cliente" : "clientes"}` : null;
}
