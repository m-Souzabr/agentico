import type { ReactNode } from "react";

export type Coluna<T> = { cabecalho: string; celula: (linha: T) => ReactNode; numerica?: boolean };

/** Tabela acessível: cabeçalhos de coluna, legenda e uma coluna de títulos de linha. */
export function Tabela<T>({ legenda, colunas, linhas, chave }: { legenda: string; colunas: readonly Coluna<T>[]; linhas: readonly T[]; chave: (l: T) => string }) {
  return (
    <div className="tabela-rolagem">
      <table className="tabela">
        <caption className="so-leitor">{legenda}</caption>
        <thead>
          <tr>
            {colunas.map((c) => (
              <th key={c.cabecalho} scope="col" className={c.numerica ? "num" : undefined}>
                {c.cabecalho}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {linhas.map((l) => (
            <tr key={chave(l)}>
              {colunas.map((c, i) =>
                i === 0 ? (
                  <th key={c.cabecalho} scope="row">
                    {c.celula(l)}
                  </th>
                ) : (
                  <td key={c.cabecalho} className={c.numerica ? "num" : undefined}>
                    {c.celula(l)}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
