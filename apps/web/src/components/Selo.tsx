import type { ReactNode } from "react";

/** Etiqueta de situação. O texto sempre diz a situação: a cor só reforça. */
export function Selo({ tom, children }: { tom: "ok" | "revisar" | "vencido" | "antigo"; children: ReactNode }) {
  return <span className={`selo selo-${tom}`}>{children}</span>;
}
