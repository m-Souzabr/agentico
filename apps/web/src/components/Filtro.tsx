export function Filtro({ rotulo, ativo, aoEscolher }: { rotulo: string; ativo: boolean; aoEscolher: () => void }) {
  return (
    <button type="button" className="filtro" aria-pressed={ativo} onClick={aoEscolher}>
      {rotulo}
    </button>
  );
}
