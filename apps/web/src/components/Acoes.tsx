import type { ReactNode } from "react";

/**
 * Barra de ações de formulários e passo a passo, sempre no mesmo lugar: voltar e descartar à esquerda;
 * salvar, sair e avançar à direita, com a ação principal por último. No celular os botões empilham, a principal em cima.
 */
export function Acoes({ voltar, children }: { voltar?: ReactNode; children?: ReactNode }) {
  return (
    <div className="acoes">
      {voltar ? <div className="acoes-lado">{voltar}</div> : null}
      {children ? <div className="acoes-lado acoes-fim">{children}</div> : null}
    </div>
  );
}
