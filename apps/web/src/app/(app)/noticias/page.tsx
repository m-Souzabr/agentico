import type { Metadata } from "next";
import { CabecalhoPagina } from "@/components/Pagina";
import { Vazio } from "@/components/Estado";

export const metadata: Metadata = { title: "Notícias" };

export default function Pagina() {
  return (
    <>
      <CabecalhoPagina titulo="Notícias da reforma" />
      <div className="conteudo">
        <Vazio titulo="Ainda não há notícias carregadas">
          <p className="nota">A única fonte é o feed da Receita Federal. A leitura entra na tarefa #66.</p>
          
        </Vazio>
      </div>
    </>
  );
}
