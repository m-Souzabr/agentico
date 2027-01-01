import type { ReactNode } from "react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

/** Os três estados que toda lista ou página com dados precisa tratar. */
const CAIXA = "flex flex-col items-center gap-2.5 rounded-xl border px-6 py-8 text-center";
const ACOES = "mt-1.5 flex flex-wrap justify-center gap-2";

export function Carregando({ texto = "Carregando" }: { texto?: string }) {
  return (
    <div className={`${CAIXA} border-dashed border-input text-muted-foreground`} role="status" aria-live="polite">
      <span className="size-6.5 animate-spin rounded-full border-3 border-border border-t-link motion-reduce:animate-none" aria-hidden="true" />
      <p>{texto}…</p>
    </div>
  );
}

export function Vazio({ titulo, children }: { titulo: string; children?: ReactNode }) {
  return (
    <div className={`${CAIXA} border-dashed border-input text-muted-foreground`}>
      <h2 className="text-lg font-bold text-foreground">{titulo}</h2>
      {children ? <div className={ACOES}>{children}</div> : null}
    </div>
  );
}

export function Erro({ titulo, detalhe, children }: { titulo: string; detalhe?: string; children?: ReactNode }) {
  return (
    <Alert variant="destructive" className={`${CAIXA} border-destructive`}>
      <AlertTitle>
        <h2 className="text-lg font-bold">{titulo}</h2>
      </AlertTitle>
      {detalhe ? <AlertDescription>{detalhe}</AlertDescription> : null}
      {children ? <div className={ACOES}>{children}</div> : null}
    </Alert>
  );
}
