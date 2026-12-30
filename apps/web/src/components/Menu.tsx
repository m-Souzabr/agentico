"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { itemAtual, itensMenu } from "@/design/menu";

export function MenuView({ caminho, sair }: { caminho: string; sair?: () => Promise<void> }) {
  const atual = itemAtual(caminho);
  return (
    <nav aria-label="Principal" className="menu">
      {itensMenu.map((item) => {
        const ativo = item === atual;
        return (
          <Link key={item.href} href={item.href} className="menu-item" aria-current={ativo ? "page" : undefined}>
            <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d={item.icone} />
            </svg>
            {item.rotulo}
          </Link>
        );
      })}
      {sair ? (
        <form action={sair} className="sair">
          <button type="submit">Sair</button>
        </form>
      ) : null}
    </nav>
  );
}

export function Menu({ sair }: { sair?: () => Promise<void> }) {
  return <MenuView caminho={usePathname()} sair={sair} />;
}
