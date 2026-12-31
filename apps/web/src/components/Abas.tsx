import type { ReactNode } from "react";
import { useSearchParams } from "react-router";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export type Aba = { id: string; rotulo: string; contador?: number; conteudo: ReactNode };

/**
 * Abas com o estado no endereço (dá para recarregar e compartilhar). Os painéis escondidos continuam montados:
 * trocar de aba não apaga o que foi digitado nem o resultado de um envio.
 */
export function Abas({ rotulo, abas, parametro = "aba", inicial }: { rotulo: string; abas: readonly Aba[]; parametro?: string; inicial?: string }) {
  const [parametros, setParametros] = useSearchParams();
  const pedida = parametros.get(parametro);
  const ativa = (abas.find((a) => a.id === pedida) ?? abas.find((a) => a.id === inicial) ?? abas[0])!.id;
  function escolher(id: string) {
    setParametros(
      (antes) => {
        const novos = new URLSearchParams(antes);
        novos.set(parametro, id);
        return novos;
      },
      { replace: true },
    );
  }
  return (
    <Tabs value={ativa} onValueChange={escolher}>
      <TabsList aria-label={rotulo}>
        {abas.map((a) => (
          // O Radix troca no mousedown; o onClick cobre leitores de tela que só disparam o clique.
          <TabsTrigger key={a.id} value={a.id} onClick={() => a.id !== ativa && escolher(a.id)}>
            {a.rotulo}
            {a.contador ? <span className="min-w-5.5 rounded-full bg-accent px-1.5 text-xs text-foreground tabular-nums">{a.contador}</span> : null}
          </TabsTrigger>
        ))}
      </TabsList>
      {abas.map((a) => (
        <TabsContent key={a.id} value={a.id} forceMount hidden={a.id !== ativa} className="flex min-w-0 animate-in flex-col gap-4.5 duration-200 fade-in-0">
          {a.conteudo}
        </TabsContent>
      ))}
    </Tabs>
  );
}
