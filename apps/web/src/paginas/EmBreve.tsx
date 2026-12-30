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

export const Noticias = () => (
  <EmBreve nome="Notícias" titulo="Notícias da reforma" vazio="Ainda não há notícias carregadas" nota="A única fonte é o feed da Receita Federal. A leitura entra na tarefa #66." />
);
export const Workflows = () => (
  <EmBreve nome="Workflows" vazio="Nenhum workflow em andamento" nota="Os cinco workflows da reforma começam por aqui. A página entra na tarefa #34." />
);
export const Dominio = () => (
  <EmBreve nome="Domínio" vazio="Nenhum relatório importado" nota="A importação dos relatórios do Domínio entra na tarefa #70." />
);
export const Clientes = () => (
  <EmBreve nome="Clientes" vazio="Página ainda não publicada" nota="O cadastro e a pasta de cada cliente entram na tarefa #101. O servidor já guarda clientes, arquivos e notas." />
);
