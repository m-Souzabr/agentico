/** Cores do protótipo aprovado. Fonte única: o CSS usa as mesmas em globals.css. */
export const cores = {
  tinta: "#15181E",
  tintaSuave: "#565B68",
  branco: "#FFFFFF",
  azul: "#2A3FB8",
  azulEscuro: "#1B2780",
  azulMenuAtivo: "#4A5EDB",
  azulBarra: "#3347C9",
  azulFundo: "#F1F3FD",
  amarelo: "#FFE84A",
  laranja: "#E8702A",
  cinzaBarra: "#9A9EAB",
  linha: "#DCDDE2",
  borda: "#B9BCC7",
  perigo: "#B3261E",
} as const;

/** Pares de texto sobre fundo que o app usa; todos precisam passar de 4,5:1 (WCAG AA). */
export const paresDeTexto: ReadonlyArray<readonly [string, keyof typeof cores, keyof typeof cores]> = [
  ["texto no fundo branco", "tinta", "branco"],
  ["texto suave no fundo branco", "tintaSuave", "branco"],
  ["texto suave no fundo azul claro", "tintaSuave", "azulFundo"],
  ["texto branco no cabeçalho azul", "branco", "azul"],
  ["texto branco no menu", "branco", "azulEscuro"],
  ["texto branco no item ativo do menu", "branco", "azulMenuAtivo"],
  ["texto na faixa amarela", "tinta", "amarelo"],
  ["texto branco no botão principal", "branco", "azul"],
  ["texto branco no botão escuro", "branco", "tinta"],
  ["link no fundo branco", "azul", "branco"],
  ["aviso de erro no fundo branco", "perigo", "branco"],
];
