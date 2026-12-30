import type { ReactNode } from "react";

/** Os três estados que toda lista ou página com dados precisa tratar. */
export function Carregando({ texto = "Carregando" }: { texto?: string }) {
  return (
    <div className="estado" role="status" aria-live="polite">
      <span className="estado-giro" aria-hidden="true" />
      <p>{texto}…</p>
    </div>
  );
}

export function Vazio({ titulo, children }: { titulo: string; children?: ReactNode }) {
  return (
    <div className="estado">
      <h2 className="estado-titulo">{titulo}</h2>
      {children ? <div className="estado-acao">{children}</div> : null}
    </div>
  );
}

export function Erro({ titulo, detalhe, children }: { titulo: string; detalhe?: string; children?: ReactNode }) {
  return (
    <div className="estado estado-erro" role="alert">
      <h2 className="estado-titulo">{titulo}</h2>
      {detalhe ? <p>{detalhe}</p> : null}
      {children ? <div className="estado-acao">{children}</div> : null}
    </div>
  );
}
