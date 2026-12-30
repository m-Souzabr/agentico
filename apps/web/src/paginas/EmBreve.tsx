import { Vazio } from "@/components/Estado";
import { CabecalhoPagina } from "@/components/Pagina";

function EmBreve({ nome, titulo = nome, vazio, nota }: { nome: string; titulo?: string; vazio: string; nota: string }) {
  return (
    <>
      <title>{`${nome} · Agentico`}</title>
      <CabecalhoPagina titulo={titulo} />
      <div className="conteudo">
        <Vazio titulo={vazio}>
          <p className="nota">{nota}</p>
        </Vazio>
      </div>
    </>
  );
}

export const Dominio = () => (
  <EmBreve nome="Domínio" vazio="Nenhum relatório importado" nota="A importação dos relatórios do Domínio entra na tarefa #70." />
);
