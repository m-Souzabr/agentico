const brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });

/** R$ 1.200, com sinal visível para variações: +R$ 1.200 ou −R$ 1.200. */
export function formatarVariacao(n: number): string {
  if (n === 0) return "R$ 0";
  return `${n < 0 ? "−" : "+"}${brl.format(Math.abs(n)).replace(/\u00a0/g, " ")}`;
}
