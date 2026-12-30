import type { Metadata } from "next";
import { CabecalhoPagina } from "@/components/Pagina";
import { Vazio } from "@/components/Estado";

export const metadata: Metadata = { title: "Pareceres" };

export default function Pagina() {
  return (
    <>
      <CabecalhoPagina titulo="Pareceres" />
      <div className="conteudo">
        <Vazio titulo="Nenhum parecer aprovado">
          <p className="nota">Os artefatos aprovados, com busca, validade e fontes, entram na tarefa #69.</p>
          
        </Vazio>
      </div>
    </>
  );
}
