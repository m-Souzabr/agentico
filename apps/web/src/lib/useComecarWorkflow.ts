import { useState } from "react";
import { useNavigate } from "react-router";
import { enviarJson, ErroDaApi } from "./api";
import { useSessao } from "./sessao";

/** Começa (ou retoma) um workflow e abre a tela dele. */
export function useComecarWorkflow() {
  const navegar = useNavigate();
  const { expirar } = useSessao();
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  async function comecar(workflow: string, cliente: string | null) {
    setErro(null);
    setEnviando(true);
    try {
      const r = (await (await enviarJson("/workflows", { workflow, cliente_id: cliente })).json()) as { id: string };
      navegar(`/workflows/${r.id}`);
    } catch (e) {
      if (e instanceof ErroDaApi && e.status === 401) return expirar();
      setErro(e instanceof ErroDaApi ? e.message : "Não foi possível começar");
      setEnviando(false);
    }
  }
  return { erro, setErro, enviando, comecar };
}
