import { useState } from "react";
import { Link, useLocation } from "react-router";
import { gruposMenu, itemAtual, itensDeConfiguracao, type ItemMenu } from "@/design/menu";
import { useSessao } from "@/lib/sessao";
import { useTema } from "@/lib/tema";

export function MenuView({ caminho, painel = false, sair, saindo = false, falhou = false }: { caminho: string; painel?: boolean; sair?: () => void; saindo?: boolean; falhou?: boolean }) {
  const atual = itemAtual(caminho);
  const [tema, alternarTema] = useTema();
  const [aberto, setAberto] = useState(false);
  const grupos = painel ? [...gruposMenu, { titulo: "Configurar", itens: itensDeConfiguracao }] : gruposMenu;
  const item = (i: ItemMenu) => {
    const miolo = (
      <>
        <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d={i.icone} />
        </svg>
        {i.rotulo}
      </>
    );
    const comum = { className: "menu-item", "aria-current": i === atual ? ("page" as const) : undefined, onClick: () => setAberto(false) };
    // O painel é do Django: precisa de um link comum, que carrega a página de novo.
    return i.href === "/admin/" ? <a href={i.href} {...comum}>{miolo}</a> : <Link to={i.href} {...comum}>{miolo}</Link>;
  };
  return (
    <nav aria-label="Principal" className="menu" onKeyDown={(e) => e.key === "Escape" && setAberto(false)}>
      <div className="menu-topo">
        <p className="menu-marca">Agentico</p>
        <button type="button" className="menu-abrir" aria-expanded={aberto} aria-controls="menu-corpo" onClick={() => setAberto(!aberto)}>
          {aberto ? "Fechar menu" : "Menu"}
        </button>
      </div>
      <div id="menu-corpo" className="menu-corpo" data-aberto={aberto}>
        {grupos.map((g, n) => (
          <div key={g.titulo}>
            <p className="menu-grupo" id={`menu-grupo-${n}`}>{g.titulo}</p>
            <ul aria-labelledby={`menu-grupo-${n}`}>
              {g.itens.map((i) => (
                <li key={i.href}>{item(i)}</li>
              ))}
            </ul>
          </div>
        ))}
        <div className="menu-rodape">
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
