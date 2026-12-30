export type ItemMenu = { rotulo: string; href: string; icone: string };

/** As seis páginas do app, na ordem do protótipo. Ícones: traços de 24x24. */
export const itensMenu: readonly ItemMenu[] = [
  { rotulo: "Carteira", href: "/", icone: "M3 4h18v16H3zM3 10h18M9 10v10" },
  { rotulo: "Notícias", href: "/noticias", icone: "M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M7.5 9h6M7.5 12.5h6M7.5 16h4" },
  { rotulo: "Workflows", href: "/workflows", icone: "M7.5 6H12a4 4 0 0 1 4 4M7.5 18H12a4 4 0 0 0 4-4M2.5 6a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M16.5 12a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M2.5 18a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0" },
  { rotulo: "Clientes", href: "/clientes", icone: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" },
  { rotulo: "Pareceres", href: "/pareceres", icone: "M6 3h8l5 5v13H6zM14 3v5h5M9 13h7M9 17h5" },
  { rotulo: "Domínio", href: "/dominio", icone: "M4 8h15M15 4l4 4-4 4M20 16H5M9 12l-4 4 4 4" },
];

/** A página atual é a do menu cujo caminho é o início do endereço (a Carteira só vale na raiz). */
export function itemAtual(caminho: string): ItemMenu | undefined {
  return itensMenu.find((i) => (i.href === "/" ? caminho === "/" : caminho === i.href || caminho.startsWith(`${i.href}/`)));
}
