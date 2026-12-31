import { useState } from "react";
import { Link, useLocation } from "react-router";
import { itemAtual, itensMenu } from "@/design/menu";
import { useSessao } from "@/lib/sessao";
import { useTema } from "@/lib/tema";

export function MenuView({ caminho, painel = false, sair, saindo = false, falhou = false }: { caminho: string; painel?: boolean; sair?: () => void; saindo?: boolean; falhou?: boolean }) {
  const atual = itemAtual(caminho);
  const [tema, alternarTema] = useTema();
  return (
    <nav aria-label="Principal" className="menu">
      {itensMenu.map((item) => {
        const ativo = item === atual;
        return (
          <Link key={item.href} to={item.href} className="menu-item" aria-current={ativo ? "page" : undefined}>
            <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d={item.icone} />
            </svg>
            {item.rotulo}
          </Link>
        );
      })}
      <div className="menu-rodape">
        {painel ? <Link to="/regras/importar">Regras</Link> : null}
        {painel ? <a href="/admin/">Painel</a> : null}
        <button type="button" onClick={alternarTema}>
          {tema === "escuro" ? "Tema claro" : "Tema escuro"}
        </button>
        {sair ? (
          <button type="button" onClick={sair} disabled={saindo}>
            Sair
          </button>
        ) : null}
        {falhou ? <span role="alert">Não saiu. Tente de novo</span> : null}
      </div>
    </nav>
  );
}

export function Menu() {
  const { usuario, sair } = useSessao();
  const { pathname } = useLocation();
  const [saindo, setSaindo] = useState(false);
  const [falhou, setFalhou] = useState(false);
  async function encerrar() {
    setSaindo(true);
    setFalhou(false);
    try {
      await sair();
    } catch {
      setSaindo(false);
      setFalhou(true);
    }
  }
  return <MenuView caminho={pathname} painel={usuario?.papel !== "usuario"} sair={encerrar} saindo={saindo} falhou={falhou} />;
}
