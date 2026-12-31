export type Noticia = {
  id: string;
  titulo: string;
  link: string;
  resumo: string;
  publicada_em: string;
  assunto: string | null;
  fonte: string;
  /** Leitura do app, à parte do texto da Receita. */
  temas?: { nome: string; providencia: string }[];
};

export type ClienteAfetado = { id: string; nome: string; motivos: string[] };

export type RespostaDeNoticias = {
  noticias: Noticia[];
  leitura: { ultima_leitura: string | null; origem: "rss" | "listagem" | null; com_falha: boolean };
  licenca: { nome: string; url: string };
};

export const FILTROS = [
  { id: "todas", rotulo: "Todas" },
  { id: "prazos", rotulo: "Prazos" },
  { id: "simples", rotulo: "Simples" },
] as const;

export type IdDoFiltro = (typeof FILTROS)[number]["id"];

const PRAZOS = /\bprazos?\b|vencimento|termina em|data[- ]limite|\bat[ée] (o )?(dia )?\d|calend[áa]rio|\bprorroga/i;
const SIMPLES = /\bsimples\b|\bMEI\b/i;

/** Filtra pelo título e pelo resumo como foram publicados; o texto nunca é alterado. */
export function noticiaCombina(n: Pick<Noticia, "titulo" | "resumo">, filtro: IdDoFiltro): boolean {
  const texto = `${n.titulo} ${n.resumo}`;
  if (filtro === "prazos") return PRAZOS.test(texto);
  if (filtro === "simples") return SIMPLES.test(texto);
  return true;
}

export function filtroDoEndereco(valor: string | null): IdDoFiltro {
  return FILTROS.find((f) => f.id === valor)?.id ?? "todas";
}

/** Mais recente primeiro; empate pela ordem em que chegou. Não confia na ordem do servidor. */
export function ordenarPorData(lista: readonly Noticia[]): Noticia[] {
  return [...lista].sort((a, b) => Date.parse(b.publicada_em) - Date.parse(a.publicada_em));
}

const DIA_E_HORA = new Intl.DateTimeFormat("pt-BR", { timeZone: "America/Sao_Paulo", dateStyle: "long", timeStyle: "short" });

/** "29 de dezembro de 2026 às 14:45", no horário de Brasília. */
export const dataEHora = (iso: string) => DIA_E_HORA.format(new Date(iso));

export function frasesDaLeitura(l: RespostaDeNoticias["leitura"]): string {
  if (!l.ultima_leitura) return "Ainda não foi possível ler a fonte";
  return `Última leitura em ${dataEHora(l.ultima_leitura)}${l.origem === "listagem" ? ", pela listagem da página" : ""}`;
}
