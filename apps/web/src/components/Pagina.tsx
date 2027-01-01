import type { ReactNode } from "react";
import { LinhasDeFundo } from "./LinhasDeFundo";
import { Trilha, type Migalha } from "./Trilha";

export function CabecalhoPagina({ titulo, data, trilha, children }: { titulo: string; data?: string; trilha?: readonly Migalha[]; children?: ReactNode }) {
  return (
    <header className="cabecalho">
      <LinhasDeFundo />
      {trilha ? <Trilha itens={trilha} /> : null}
      <div className="cabecalho-linha">
        <h1>{titulo}</h1>
        {data ? <p className="cabecalho-data">{data}</p> : null}
      </div>
      {children}
      <p className="credito-foto">Foto: Agência Senado, CC BY 2.0, escurecida</p>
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
