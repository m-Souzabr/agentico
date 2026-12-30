export type Relatorio = {
  notas_importadas: { arquivo: string; chave: string; numero: string; itens: number; divergencias: string[]; situacao: string }[];
  duplicadas: { arquivo: string; referencia: string; igual_a: string; conteudo_identico: boolean; ja_importada: boolean }[];
  invalidas: { arquivo: string; motivo: string }[];
  sped: { arquivo: string; periodo: string; documentos: number; itens: number; divergencias: string[]; avisos: string[] }[];
};

export type NotaListada = {
  id: string;
  chave: string;
  modelo: string;
  numero: string;
  emissao: string;
  saida: boolean | null;
  situacao: string;
  itens: number;
  total_nota: string | null;
  divergencias: number;
};

const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`;

/** Frase do resultado do envio, sem esconder o que deu errado. */
export function resumoDaImportacao(r: Relatorio): string {
  const partes: string[] = [];
  if (r.notas_importadas.length) partes.push(plural(r.notas_importadas.length, "nota importada", "notas importadas"));
  if (r.sped.length) partes.push(plural(r.sped.length, "SPED importado", "SPED importados"));
  if (r.duplicadas.length) partes.push(plural(r.duplicadas.length, "arquivo repetido", "arquivos repetidos"));
  if (r.invalidas.length) partes.push(plural(r.invalidas.length, "arquivo recusado", "arquivos recusados"));
  return partes.length ? partes.join(", ") : "Nenhum arquivo processado";
}

export function descricaoDaDuplicada(d: Relatorio["duplicadas"][number]): string {
  if (d.ja_importada) return "Já importada antes";
  return d.conteudo_identico ? `Mesmo arquivo que ${d.igual_a}` : `Mesma chave que ${d.igual_a}, mas com conteúdo diferente: confira qual vale`;
}

export function totalDeDivergencias(r: Relatorio): number {
  return r.notas_importadas.reduce((n, x) => n + x.divergencias.length, 0) + r.sped.reduce((n, x) => n + x.divergencias.length, 0);
}
