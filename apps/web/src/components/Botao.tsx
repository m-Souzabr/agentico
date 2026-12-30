import { Link } from "react-router";
import type { ButtonHTMLAttributes, ReactNode } from "react";

type Variante = "principal" | "contorno" | "escuro";

const classe = (v: Variante) => `botao botao-${v}`;

export function Botao({ variante = "principal", ...props }: { variante?: Variante } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" className={classe(variante)} {...props} />;
}

export function BotaoLink({ href, variante = "principal", children }: { href: string; variante?: Variante; children: ReactNode }) {
  return (
    <Link to={href} className={classe(variante)}>
      {children}
    </Link>
  );
}
