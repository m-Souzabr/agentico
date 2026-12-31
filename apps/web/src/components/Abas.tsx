import type { KeyboardEvent, ReactNode } from "react";
import { useSearchParams } from "react-router";

export type Aba = { id: string; rotulo: string; contador?: number; conteudo: ReactNode };

/**
 * Abas com o estado no endereço (dá para recarregar e compartilhar). Os painéis escondidos continuam montados:
 * trocar de aba não apaga o que foi digitado nem o resultado de um envio.
 */
export function Abas({ rotulo, abas, parametro = "aba", inicial }: { rotulo: string; abas: readonly Aba[]; parametro?: string; inicial?: string }) {
  const [parametros, setParametros] = useSearchParams();
  const pedida = parametros.get(parametro);
  const ativa = (abas.find((a) => a.id === pedida) ?? abas.find((a) => a.id === inicial) ?? abas[0])!.id;
  function escolher(id: string) {
    setParametros(
      (antes) => {
        const novos = new URLSearchParams(antes);
        novos.set(parametro, id);
        return novos;
      },
      { replace: true },
    );
  }
  function teclar(e: KeyboardEvent<HTMLDivElement>) {
    const i = abas.findIndex((a) => a.id === ativa);
    const destino = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: abas.length - 1 }[e.key];
    if (destino === undefined) return;
    e.preventDefault();
    const proxima = abas[(destino + abas.length) % abas.length]!;
    escolher(proxima.id);
    document.getElementById(`aba-${parametro}-${proxima.id}`)?.focus();
  }
  return (
    <div className="abas">
      <div role="tablist" aria-label={rotulo} className="abas-lista" onKeyDown={teclar}>
        {abas.map((a) => (
          <button
            key={a.id}
            id={`aba-${parametro}-${a.id}`}
            type="button"
            role="tab"
            className="aba"
            aria-selected={a.id === ativa}
            aria-controls={`painel-${parametro}-${a.id}`}
            tabIndex={a.id === ativa ? 0 : -1}
            onClick={() => escolher(a.id)}
          >
            {a.rotulo}
            {a.contador ? <span className="aba-contador">{a.contador}</span> : null}
          </button>
        ))}
      </div>
      {abas.map((a) => (
        <div key={a.id} id={`painel-${parametro}-${a.id}`} role="tabpanel" aria-labelledby={`aba-${parametro}-${a.id}`} className="aba-painel" hidden={a.id !== ativa}>
          {a.conteudo}
        </div>
      ))}
    </div>
  );
}
