import type { ReactNode } from "react";
import { sair } from "@/app/login/actions";
import { Menu } from "@/components/Menu";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <div className="app">
      <a href="#conteudo" className="pular">
        Pular para o conteúdo
      </a>
      <Menu sair={sair} />
      <main id="conteudo" className="principal" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}
