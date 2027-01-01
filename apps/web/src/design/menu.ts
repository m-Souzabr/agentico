export type ItemMenu = { rotulo: string; href: string; icone: string };
export type GrupoMenu = { titulo: string; itens: readonly ItemMenu[] };

/** O menu segue o trabalho do contador: acompanhar, reunir os dados, analisar e entregar. Ícones: traços de 24x24. */
export const gruposMenu: readonly GrupoMenu[] = [
  {
    titulo: "Acompanhar",
    itens: [
      { rotulo: "Carteira", href: "/", icone: "M3 4h18v16H3zM3 10h18M9 10v10" },
      { rotulo: "Tarefas", href: "/tarefas", icone: "M4 6l2 2 3-3M4 12l2 2 3-3M4 18l2 2 3-3M13 7h7M13 13h7M13 19h7" },
      { rotulo: "Notícias", href: "/noticias", icone: "M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M7.5 9h6M7.5 12.5h6M7.5 16h4" },
    ],
  },
  {
    titulo: "Reunir dados",
    itens: [
      { rotulo: "Clientes", href: "/clientes", icone: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" },
      { rotulo: "Importar do Domínio", href: "/clientes/importar", icone: "M12 3v12M7 10l5 5 5-5M4 20h16" },
    ],
  },
  {
    titulo: "Analisar e entregar",
    itens: [
      { rotulo: "Assistente", href: "/assistente", icone: "M4 5h16v11H11l-5 4v-4H4zM8 9h8M8 12h5" },
      { rotulo: "Workflows", href: "/workflows", icone: "M7.5 6H12a4 4 0 0 1 4 4M7.5 18H12a4 4 0 0 0 4-4M2.5 6a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M16.5 12a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M2.5 18a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0" },
      { rotulo: "Pareceres", href: "/pareceres", icone: "M6 3h8l5 5v13H6zM14 3v5h5M9 13h7M9 17h5" },
    ],
  },
];

/** Só para quem administra: o painel é do Django, fora da interface. */
export const itensDeConfiguracao: readonly ItemMenu[] = [
  { rotulo: "Escritório", href: "/escritorio", icone: "M4 21V5l8-2v18M12 8h8v13M3 21h18M7 8h2M7 12h2M7 16h2M15 12h2M15 16h2" },
  { rotulo: "Regras fiscais", href: "/regras/importar", icone: "M4 6h10M18 6h2M4 12h2M10 12h10M4 18h12M16 4v4M8 10v4M18 16v4" },
  { rotulo: "Painel", href: "/admin/", icone: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z" },
];

export const itensMenu: readonly ItemMenu[] = gruposMenu.flatMap((g) => g.itens);

/** A página atual é o item de caminho mais longo que inicia o endereço (a Carteira só vale na raiz). */
export function itemAtual(caminho: string): ItemMenu | undefined {
  return [...itensMenu, ...itensDeConfiguracao]
    .filter((i) => (i.href === "/" ? caminho === "/" : caminho === i.href || caminho.startsWith(`${i.href.replace(/\/$/, "")}/`)))
    .sort((a, b) => b.href.length - a.href.length)[0];
}
