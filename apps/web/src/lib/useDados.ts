import { useEffect, useState } from "react";
import { chamarJson, ErroDaApi } from "./api";
import { useSessao } from "./sessao";

export type Consulta<T> = { estado: "carregando" } | { estado: "erro"; status: number; mensagem: string } | { estado: "pronto"; dados: T };

/** Busca os dados de uma página. Sessão vencida leva ao login; trocar o caminho descarta a resposta antiga; mudar `versao` busca de novo sem piscar a tela. */
export function useDados<T>(caminho: string, versao = 0): Consulta<T> {
  const { expirar } = useSessao();
  const [guardado, setGuardado] = useState<{ caminho: string; consulta: Consulta<T> } | null>(null);
  useEffect(() => {
    const parar = new AbortController();
    chamarJson<T>(caminho, { signal: parar.signal }).then(
      (dados) => {
        if (!parar.signal.aborted) setGuardado({ caminho, consulta: { estado: "pronto", dados } });
      },
      (e: unknown) => {
        if (parar.signal.aborted) return;
        if (e instanceof ErroDaApi && e.status === 401) return expirar();
        const status = e instanceof ErroDaApi ? e.status : 0;
        setGuardado({ caminho, consulta: { estado: "erro", status, mensagem: e instanceof ErroDaApi ? e.message : "Não foi possível concluir" } });
      },
    );
    return () => parar.abort();
  }, [caminho, versao, expirar]);
  return guardado?.caminho === caminho ? guardado.consulta : { estado: "carregando" };
}
