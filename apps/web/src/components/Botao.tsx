import { Link } from "react-router";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Button } from "@/components/ui/button";

type Variante = "principal" | "contorno" | "escuro";

const VARIANTES = { principal: "default", contorno: "outline", escuro: "escuro" } as const;

export function Botao({ variante = "principal", ...props }: { variante?: Variante } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return <Button type="button" variant={VARIANTES[variante]} {...props} />;
}

export function BotaoLink({ href, variante = "principal", children }: { href: string; variante?: Variante; children: ReactNode }) {
  return (
    <Button asChild variant={VARIANTES[variante]}>
      <Link to={href}>{children}</Link>
    </Button>
  );
}
