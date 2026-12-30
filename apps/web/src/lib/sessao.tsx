import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { chamarJson, enviarJson, ErroDaApi } from "./api";

export type Usuario = { id: string; nome: string; email: string; papel: "administrador" | "contador_responsavel" | "usuario" };

type Sessao = {
  estado: "carregando" | "pronta" | "falhou";
  usuario: Usuario | null;
  expirou: boolean;
  falha?: string;
  recarregar: () => void;
  entrar: (email: string, senha: string) => Promise<Usuario>;
  sair: () => Promise<void>;
  expirar: () => void;
};

type Dados = Pick<Sessao, "estado" | "usuario" | "expirou" | "falha">;

const Contexto = createContext<Sessao | null>(null);

export function SessaoProvider({ children }: { children: ReactNode }) {
  const [dados, setDados] = useState<Dados>({ estado: "carregando", usuario: null, expirou: false });
  const [tentativa, setTentativa] = useState(0);

  useEffect(() => {
    const parar = new AbortController();
    chamarJson<{ usuario: Usuario | null }>("/sessao", { signal: parar.signal }).then(
      ({ usuario }) => setDados({ estado: "pronta", usuario, expirou: false }),
      (e: unknown) => {
        if (!parar.signal.aborted) setDados({ estado: "falhou", usuario: null, expirou: false, falha: e instanceof ErroDaApi ? e.message : undefined });
      },
    );
    return () => parar.abort();
  }, [tentativa]);

  const recarregar = useCallback(() => {
    setDados({ estado: "carregando", usuario: null, expirou: false });
    setTentativa((n) => n + 1);
  }, []);
  const expirar = useCallback(() => setDados({ estado: "pronta", usuario: null, expirou: true }), []);
  const entrar = useCallback(async (email: string, senha: string) => {
    const { usuario } = (await (await enviarJson("/login", { email, senha })).json()) as { usuario: Usuario };
    setDados({ estado: "pronta", usuario, expirou: false });
    return usuario;
  }, []);
  const sair = useCallback(async () => {
    try {
      await enviarJson("/logout");
    } catch (e) {
      // Sessão já vencida também é uma saída; outra falha precisa aparecer, porque a sessão continua aberta.
      if (!(e instanceof ErroDaApi && e.status === 401)) throw e;
    }
    setDados({ estado: "pronta", usuario: null, expirou: false });
  }, []);

  const valor = useMemo(() => ({ ...dados, recarregar, entrar, sair, expirar }), [dados, recarregar, entrar, sair, expirar]);
  return <Contexto value={valor}>{children}</Contexto>;
}

export function useSessao(): Sessao {
  const s = useContext(Contexto);
  if (!s) throw new Error("useSessao fora do SessaoProvider");
  return s;
}
