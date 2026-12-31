import { useEffect, useState } from "react";
import { enviarJson, ErroDaApi } from "./api";
import { useSessao } from "./sessao";
import { algumaRodando, type Andamento } from "./workflows";

const INTERVALO_DA_CONSULTA_MS = 2000;

export type Acao = (caminho: string, corpo?: unknown) => Promise<boolean>;

/** Roda uma ação do andamento, mostra o erro do servidor e pede a tela de novo. */
export function useAcao(aoMudar: () => void) {
  const { expirar } = useSessao();
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const executar: Acao = async (caminho, corpo) => {
    setErro(null);
    setOcupado(true);
    try {
      await enviarJson(caminho, corpo);
      aoMudar();
      return true;
    } catch (e) {
      if (e instanceof ErroDaApi && e.status === 401) expirar();
      else setErro(e instanceof ErroDaApi ? e.message : "Não foi possível concluir");
      return false;
    } finally {
      setOcupado(false);
    }
  };
  return { executar, erro, ocupado, limparErro: () => setErro(null) };
}

/** Enquanto alguma etapa roda no servidor, pede o andamento de novo. */
export function useAcompanhar(a: Andamento, recarregar: () => void) {
  const rodando = algumaRodando(a);
  useEffect(() => {
    if (!rodando) return;
    const relogio = setInterval(recarregar, INTERVALO_DA_CONSULTA_MS);
    return () => clearInterval(relogio);
  }, [rodando, recarregar]);
}
