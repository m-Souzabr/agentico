import type { ReactNode } from "react";

export function CabecalhoPagina({ titulo, data, children }: { titulo: string; data?: string; children?: ReactNode }) {
  return (
    <header className="cabecalho">
      <div className="cabecalho-linha">
        <h1>{titulo}</h1>
        {data ? <p className="cabecalho-data">{data}</p> : null}
      </div>
      {children}
    </header>
  );
}

/** Faixa amarela de "comece por aqui". */
export function Destaque({ chamada, texto, acao }: { chamada: string; texto: string; acao?: ReactNode }) {
  return (
    <div className="destaque">
      <span>
        <span className="destaque-chamada">{chamada}</span>
        <span className="destaque-texto">{texto}</span>
      </span>
      {acao}
    </div>
  );
}

export function Secao({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <section className="secao">
      <h2>{titulo}</h2>
      {children}
    </section>
  );
}
