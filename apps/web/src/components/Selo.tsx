import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";

/** Etiqueta de situação. O texto sempre diz a situação: a cor só reforça. */
export function Selo({ tom, children }: { tom: "ok" | "revisar" | "vencido" | "antigo"; children: ReactNode }) {
  return <Badge variant={tom}>{children}</Badge>;
}
