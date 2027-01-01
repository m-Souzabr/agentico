import { MESES } from "./clientes";

export type ParecerResumo = {
  id: string;
  cliente_id: string;
  cliente_nome: string;
  titulo: string;
  competencia: string | null;
  validade: string | null;
  vencido: boolean;
  estado: "aprovado" | "revisar";
  aprovado_em: string | null;
  versao: number;
};

export type ParecerCompleto = Omit<ParecerResumo, "estado"> & {
  estado: "aprovado" | "revisar" | "substituido";
  conteudo_md: string;
  fontes: string[];
  regras: { tributo: string; chave: string; versao: string }[];
  aprovador: string | null;
  versoes: { id: string; versao: number; estado: string }[];
};

export type Item = { rotulo: string; valor: string };
export type ParecerLido = { conclusao: string | null; premissas: Item[]; resultado: Item[]; condicoes: string[]; outras: { titulo: string; itens: Item[] }[]; temEstrutura: boolean };

const semAcento = (t: string) => t.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();

function tirarCabecalho(linhas: string[]): string[] {
  if (linhas[0]?.trim() !== "---") return linhas;
  const fim = linhas.findIndex((l, i) => i > 0 && l.trim() === "---");
  return fim === -1 ? linhas : linhas.slice(fim + 1);
}

function itens(linhas: string[]): Item[] {
  return linhas.flatMap((l) => {
    const m = /^\s*[-*]\s+(.*)$/.exec(l);
    if (!m) return [];
    const texto = m[1]!.trim();
    const i = texto.indexOf(": ");
    return [i === -1 ? { rotulo: texto, valor: "" } : { rotulo: texto.slice(0, i), valor: texto.slice(i + 2).trim() }];
  });
}

/** Na tela do app, o gráfico do parecer aparece como lista: sem as opções de desenho, que só servem ao documento do cliente. */
function blocoExtra(titulo: string, lista: Item[]): { titulo: string; itens: Item[] } {
  const grafico = /^gr[áa]fico:\s*(.+)$/i.exec(titulo);
  if (!grafico) return { titulo, itens: lista };
  return { titulo: grafico[1]!, itens: lista.filter((i) => !["tipo", "destaque"].includes(semAcento(i.rotulo))) };
}

const BLOCOS = new Set(["conclusao", "premissas", "resultado", "quando rever"]);

/**
 * Lê o texto aprovado do parecer em blocos (Conclusão, Premissas, Resultado, Quando rever e as demais seções em lista).
 * Só reorganiza o que está escrito: não calcula nem corrige nenhum número.
 */
export function lerParecer(md: string): ParecerLido {
  const secoes = new Map<string, string[]>();
  const titulos = new Map<string, string>();
  let atual: string[] | null = null;
  for (const linha of tirarCabecalho(md.split(/\r?\n/))) {
    const h = /^##\s+(.+?)\s*#*\s*$/.exec(linha);
    if (h) {
      atual = [];
      secoes.set(semAcento(h[1]!), atual);
      titulos.set(semAcento(h[1]!), h[1]!);
    } else if (/^#\s/.test(linha)) {
      atual = null;
    } else atual?.push(linha);
  }
  const texto = (linhas?: string[]) => {
    const t = (linhas ?? []).filter((l) => !/^\s*[-*]\s/.test(l)).join(" ").replace(/\s+/g, " ").trim();
    return t || null;
  };
  const conclusao = texto(secoes.get("conclusao"));
  const premissas = itens(secoes.get("premissas") ?? []);
  const resultado = itens(secoes.get("resultado") ?? []);
  const condicoes = itens(secoes.get("quando rever") ?? []).map((i) => (i.valor ? `${i.rotulo}: ${i.valor}` : i.rotulo));
  const outras = [...secoes].filter(([chave]) => !BLOCOS.has(chave)).map(([chave, linhas]) => blocoExtra(titulos.get(chave)!, itens(linhas))).filter((s) => s.itens.length > 0);
  return { conclusao, premissas, resultado, condicoes, outras, temEstrutura: Boolean(conclusao || premissas.length || resultado.length || condicoes.length) };
}

const MONETARIO = /^([-−–]?)\s*R\$\s*(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d{1,2}))?$/;

/** Valor em reais só quando o texto é exatamente um valor ("R$ 12.300,50", "−R$ 4.500"). Senão, null. */
export function valorMonetario(texto: string): number | null {
  const m = MONETARIO.exec(texto.trim());
  if (!m) return null;
  const n = Number(m[2]!.replace(/\./g, "")) + (m[3] ? Number(m[3].padEnd(2, "0")) / 100 : 0);
  return m[1] ? -n : n;
}

export type Barra = { rotulo: string; texto: string; valor: number; fracao: number };

/** Barras do resultado: só itens que são um valor em reais; com menos de dois, não há o que comparar. */
export function barrasDoResultado(resultado: readonly Item[]): Barra[] {
  const com = resultado.flatMap((i) => {
    const v = valorMonetario(i.valor);
    return v === null ? [] : [{ rotulo: i.rotulo, texto: i.valor, valor: v }];
  });
  if (com.length < 2) return [];
  const maximo = Math.max(...com.map((b) => Math.abs(b.valor))) || 1;
  return com.map((b) => ({ ...b, fracao: Math.abs(b.valor) / maximo }));
}

/** "2027-09-01" -> "1º de setembro de 2027"; com horário, usa o dia de São Paulo. */
export function dataPorExtenso(valor: string): string {
  let iso = valor;
  if (valor.length > 10) iso = new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Sao_Paulo" }).format(new Date(valor));
  const [ano, mes, dia] = iso.slice(0, 10).split("-").map(Number) as [number, number, number];
  return `${dia === 1 ? "1º" : dia} de ${MESES[mes - 1]} de ${ano}`;
}

/** Quanto da validade já passou, de 0 a 100, entre a aprovação e a data de revisão. */
export function percentualDaValidade(aprovadoEm: string | null, validade: string | null, hoje: Date): number | null {
  if (!aprovadoEm || !validade) return null;
  const ini = new Date(aprovadoEm).getTime();
  const fim = new Date(`${validade}T23:59:59-03:00`).getTime();
  if (!(fim > ini)) return 100;
  return Math.round(Math.min(Math.max((hoje.getTime() - ini) / (fim - ini), 0), 1) * 100);
}

export function situacaoDoParecer(p: { estado: string; vencido: boolean }): { rotulo: string; tom: "ok" | "revisar" | "vencido" | "antigo" } {
  if (p.estado === "revisar") return { rotulo: "Revisar", tom: "revisar" };
  if (p.estado === "substituido") return { rotulo: "Substituído", tom: "antigo" };
  if (p.vencido) return { rotulo: "Vencido", tom: "vencido" };
  return { rotulo: "Aprovado", tom: "ok" };
}

export function textoDaValidade(validade: string | null, vencido: boolean): string {
  if (!validade) return "Sem data de validade definida.";
  return vencido
    ? `Venceu em ${dataPorExtenso(validade)}. Refaça a análise antes de usar.`
    : `Revisar em ${dataPorExtenso(validade)}, ou antes se a tabela fiscal mudar.`;
}

/** "CBS · aliquota (revisão em 30 de dezembro de 2026)": a versão guarda `id@data da revisão`. */
export function rotuloDaRegra(r: { tributo: string; chave: string; versao: string }): string {
  const revisao = r.versao.split("@")[1];
  const data = revisao && !Number.isNaN(Date.parse(revisao)) ? dataPorExtenso(revisao) : null;
  return `${r.tributo} · ${r.chave}${data ? ` (revisão em ${data})` : ""}`;
}
