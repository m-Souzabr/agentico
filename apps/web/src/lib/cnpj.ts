const PESOS_1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
const PESOS_2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];

export function normalizarCnpj(texto: string): string {
  return texto.replace(/[.\-/\s]/g, "").toUpperCase();
}

function digito(base: string, pesos: number[]): number {
  const soma = [...base].reduce((acc, c, i) => acc + (c.charCodeAt(0) - 48) * pesos[i]!, 0);
  const resto = soma % 11;
  return resto < 2 ? 0 : 11 - resto;
}

/** Devolve a mensagem de erro, ou null se o CNPJ (numérico ou com letras) é válido. Mesma regra do servidor. */
export function erroDoCnpj(texto: string): string | null {
  const c = normalizarCnpj(texto);
  if (!/^[0-9A-Z]{12}[0-9]{2}$/.test(c)) return "O CNPJ tem 14 posições: 12 letras ou números e 2 dígitos";
  if (new Set(c).size === 1) return "CNPJ inválido";
  const d1 = digito(c.slice(0, 12), PESOS_1);
  const d2 = digito(c.slice(0, 12) + d1, PESOS_2);
  return c.slice(12) === `${d1}${d2}` ? null : "Os dígitos verificadores do CNPJ não conferem";
}

export function formatarCnpj(c: string): string {
  return `${c.slice(0, 2)}.${c.slice(2, 5)}.${c.slice(5, 8)}/${c.slice(8, 12)}-${c.slice(12)}`;
}
