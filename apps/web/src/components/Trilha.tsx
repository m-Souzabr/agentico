import { Link } from "react-router";

export type Migalha = { rotulo: string; href?: string };

/** Trilha "onde estou": sempre começa na Carteira, o último item é a página atual. */
export function Trilha({ itens }: { itens: readonly Migalha[] }) {
  return (
    <nav aria-label="Você está em" className="trilha">
      <ol aria-label="Trilha">
        {[{ rotulo: "Início", href: "/" }, ...itens].map((m, i) => (
          <li key={i}>{i < itens.length && m.href ? <Link to={m.href}>{m.rotulo}</Link> : <span aria-current={i === itens.length ? "page" : undefined}>{m.rotulo}</span>}</li>
        ))}
      </ol>
    </nav>
  );
}
