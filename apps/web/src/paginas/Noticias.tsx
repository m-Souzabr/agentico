import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { Filtro } from "@/components/Filtro";
import { CabecalhoPagina } from "@/components/Pagina";
import { dataPorExtenso } from "@/lib/pareceres";
import { filtroDoEndereco, FILTROS, frasesDaLeitura, noticiaCombina, ordenarPorData, type ClienteAfetado, type Noticia, type RespostaDeNoticias } from "@/lib/noticias";
import { useDados } from "@/lib/useDados";

function Fonte({ n }: { n: Noticia }) {
  return (
    <p className="noticia-fonte">
      Fonte: {n.fonte} · <time dateTime={n.publicada_em}>{dataPorExtenso(n.publicada_em)}</time>
    </p>
  );
}

function Afetados({ id }: { id: string }) {
  const consulta = useDados<ClienteAfetado[]>(`/noticias/${id}/clientes`);
  if (consulta.estado === "carregando") return <p className="nota" role="status">Procurando na carteira…</p>;
  if (consulta.estado === "erro") return <p role="alert" className="campo-erro">{consulta.mensagem}</p>;
  if (consulta.dados.length === 0) return <p className="nota">Nenhum cliente da carteira se encaixa.</p>;
  return (
    <ul className="lista-simples" aria-label="Clientes que podem ser afetados">
      {consulta.dados.map((c) => (
        <li key={c.id}>
          <Link to={`/clientes/${c.id}`}>{c.nome}</Link>: {c.motivos.join("; ")}
        </li>
      ))}
    </ul>
  );
}

/** Comentário do app, separado do texto publicado: a licença não permite alterar a notícia. */
function LeituraDoApp({ n }: { n: Noticia }) {
  const [aberto, setAberto] = useState(false);
  if (!n.temas?.length) return null;
  return (
    <details className="leitura-do-app" onToggle={(e) => setAberto(e.currentTarget.open)}>
      <summary>O que fazer e quem pode ser afetado<span className="so-leitor">: {n.titulo}</span></summary>
      <p className="nota">Leitura do Agentico pelas palavras da notícia. Não faz parte do texto da Receita Federal.</p>
      <ul className="lista-simples">
        {n.temas.map((t) => (
          <li key={t.nome}><strong>{t.nome}:</strong> {t.providencia}</li>
        ))}
      </ul>
      {aberto ? <Afetados id={n.id} /> : null}
    </details>
  );
}

function Lista({ notas }: { notas: readonly Noticia[] }) {
  return (
    <ul className="noticias">
      {notas.map((n) => (
        <li key={n.id} className="noticia">
          <h3>
            <a href={n.link} target="_blank" rel="noopener noreferrer">
              {n.titulo}
              <span className="so-leitor"> (abre o site da Receita Federal em outra aba)</span>
            </a>
          </h3>
          {n.resumo ? <p className="noticia-resumo">{n.resumo}</p> : null}
          <Fonte n={n} />
          <LeituraDoApp n={n} />
        </li>
      ))}
    </ul>
  );
}

export function Noticias() {
  const [parametros, setParametros] = useSearchParams();
  const filtro = filtroDoEndereco(parametros.get("filtro"));
  const consulta = useDados<RespostaDeNoticias>("/noticias");
  const pronto = consulta.estado === "pronto" ? consulta.dados : null;
  const todas = pronto ? ordenarPorData(pronto.noticias) : [];
  const visiveis = todas.filter((n) => noticiaCombina(n, filtro));
  const [destaque, ...demais] = visiveis;
  return (
    <>
      <title>Notícias · Agentico</title>
      <CabecalhoPagina trilha={[{ rotulo: "Notícias" }]} titulo="Notícias da reforma" data={pronto ? frasesDaLeitura(pronto.leitura) : undefined} />
      <div className="conteudo">
        {consulta.estado === "carregando" ? (
          <Carregando texto="Carregando as notícias" />
        ) : consulta.estado === "erro" ? (
          <Erro titulo="Não foi possível carregar as notícias" detalhe={consulta.mensagem} />
        ) : (
          <>
            {pronto?.leitura.com_falha ? (
              <p role="status" className="aviso-fonte">
                {todas.length > 0
                  ? "Não foi possível atualizar agora a lista da Receita Federal. Estas são as notícias já guardadas; o app tenta de novo em alguns minutos."
                  : "A Receita Federal não respondeu agora. O app tenta de novo em alguns minutos."}
              </p>
            ) : null}
            <div className="grupo" role="group" aria-label="Filtrar notícias">
              {FILTROS.map((f) => (
                <Filtro key={f.id} rotulo={f.rotulo} ativo={filtro === f.id} aoEscolher={() => setParametros(f.id === "todas" ? {} : { filtro: f.id })} />
              ))}
            </div>
            {visiveis.length === 0 ? (
              <Vazio titulo={todas.length === 0 ? "Ainda não há notícias carregadas" : "Nenhuma notícia neste filtro"}>
                <p className="nota">
                  {todas.length === 0 ? "As notícias aparecem aqui assim que o app conseguir ler a fonte." : "Escolha “Todas” para ver a lista completa."}
                </p>
              </Vazio>
            ) : (
              <>
                {destaque ? (
                  <article className="noticia-destaque" aria-labelledby="destaque-titulo">
                    <p className="noticia-chamada">Mais recente</p>
                    <h2 id="destaque-titulo">
                      <a href={destaque.link} target="_blank" rel="noopener noreferrer">
                        {destaque.titulo}
                        <span className="so-leitor"> (abre o site da Receita Federal em outra aba)</span>
                      </a>
                    </h2>
                    {destaque.resumo ? <p className="noticia-resumo">{destaque.resumo}</p> : null}
                    <Fonte n={destaque} />
                  </article>
                ) : null}
                {destaque ? <LeituraDoApp n={destaque} /> : null}
                {demais.length > 0 ? <Lista notas={demais} /> : null}
              </>
            )}
            <p className="nota">
              Notícias da Receita Federal, mostradas como foram publicadas, sob a licença{" "}
              <a href={pronto?.licenca.url} target="_blank" rel="noopener noreferrer">
                {pronto?.licenca.nome}
              </a>
              . O app não altera o texto.
            </p>
          </>
        )}
      </div>
    </>
  );
}
