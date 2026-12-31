export type Passo = { nome: string; dica?: string; feito?: boolean };

/** Passo a passo numerado. Sem `aoEscolher`, só mostra onde a pessoa está. */
export function Passos({ passos, atual, aoEscolher }: { passos: readonly Passo[]; atual: number; aoEscolher?: (i: number) => void }) {
  return (
    <nav aria-label="Etapas" className="passos">
      <ol>
        {passos.map((p, i) => {
          const miolo = (
            <>
              <span className="etapa-numero" aria-hidden="true">{p.feito ? "✓" : i + 1}</span>
              <span>
                {p.nome}
                {p.dica ? <span className="dica">{p.dica}</span> : null}
              </span>
            </>
          );
          const marca = i === atual ? ("step" as const) : undefined;
          return (
            <li key={p.nome} className={p.feito ? "passo-feito" : undefined}>
              {aoEscolher ? (
                <button type="button" className="passo" aria-current={marca} onClick={() => aoEscolher(i)}>{miolo}</button>
              ) : (
                <span className="passo" aria-current={marca}>{miolo}</span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
