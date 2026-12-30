import type { Metadata } from "next";
import { CabecalhoPagina } from "@/components/Pagina";
import { Vazio } from "@/components/Estado";

export const metadata: Metadata = { title: "Workflows" };

export default function Pagina() {
  return (
    <>
      <CabecalhoPagina titulo="Workflows" />
      <div className="conteudo">
        <Vazio titulo="Nenhum workflow em andamento">
          <p className="nota">Os cinco workflows da reforma começam por aqui. A página entra na tarefa #34.</p>
          
        </Vazio>
      </div>
    </>
  );
}
