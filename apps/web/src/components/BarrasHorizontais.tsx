import type { Barra } from "@/lib/pareceres";

/** Comparação de valores em reais: o tamanho segue o valor, o texto é o do parecer aprovado. */
export function BarrasHorizontais({ barras }: { barras: readonly Barra[] }) {
  return (
    <ul className="barras-h" aria-label="Comparação dos valores do resultado">
      {barras.map((b, i) => (
        <li key={b.rotulo}>
          <span className="barras-h-linha">
            <span>{b.rotulo}</span>
            <strong>{b.texto}</strong>
          </span>
          <span className="barras-h-trilho" aria-hidden="true">
            <span className={b.valor < 0 ? "barras-h-neg" : i === 0 ? "barras-h-base" : "barras-h-pos"} style={{ width: `${Math.max(b.fracao * 100, 1)}%` }} />
          </span>
        </li>
      ))}
    </ul>
  );
}
