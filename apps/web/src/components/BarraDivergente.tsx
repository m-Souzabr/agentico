/** Barra de impacto: para a direita (azul) ganha, para a esquerda (laranja) paga mais. */
export function BarraDivergente({ valor, maximo, descricao }: { valor: number; maximo: number; descricao: string }) {
  const largura = Math.min(Math.abs(valor) / maximo, 1) * 50;
  const negativo = valor < 0;
  return (
    <span className="barra" role="img" aria-label={descricao}>
      <span
        className={negativo ? "barra-neg" : "barra-pos"}
        style={{ width: `${largura}%`, left: negativo ? `${50 - largura}%` : "50%" }}
      />
    </span>
  );
}
