const trajetos = [
  "M0 170 C260 170 360 60 640 90 S940 150 1040 96",
  "M0 120 C220 130 420 190 660 140 S930 60 1040 96",
  "M0 40 C300 20 430 140 700 120 S960 80 1040 96",
];

/** Enfeite do tema escuro: linhas paradas que convergem para um ponto, o motor de IA. Não informa nada, por isso fica fora da leitura de tela. */
export function LinhasDeFundo() {
  return (
    <svg className="linhas-fundo" aria-hidden="true" viewBox="0 0 1200 200" preserveAspectRatio="none">
      {trajetos.map((d) => (
        <path key={d} d={d} />
      ))}
      <path d="M1040 96h0" className="no" />
    </svg>
  );
}
