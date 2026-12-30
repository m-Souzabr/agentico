import type { Metadata } from "next";
import { CabecalhoPagina } from "@/components/Pagina";
import { Vazio } from "@/components/Estado";

export const metadata: Metadata = { title: "Domínio" };

export default function Pagina() {
  return (
    <>
      <CabecalhoPagina titulo="Domínio" />
      <div className="conteudo">
        <Vazio titulo="Nenhum relatório importado">
          <p className="nota">A importação dos relatórios do Domínio entra na tarefa #70.</p>
          
        </Vazio>
      </div>
    </>
  );
}
