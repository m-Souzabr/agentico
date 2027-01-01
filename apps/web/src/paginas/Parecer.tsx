import { Button } from "@/components/ui/button";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { Abas } from "@/components/Abas";
import { Link, useParams } from "react-router";
import { Botao, BotaoLink } from "@/components/Botao";
import { BarrasHorizontais } from "@/components/BarrasHorizontais";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { Selo } from "@/components/Selo";
import { barrasDoResultado, dataPorExtenso, lerParecer, percentualDaValidade, rotuloDaRegra, situacaoDoParecer, textoDaValidade, type ParecerCompleto } from "@/lib/pareceres";
import { useComecarWorkflow } from "@/lib/useComecarWorkflow";
import { useDados } from "@/lib/useDados";

export function Parecer() {
  const { id = "" } = useParams();
  const consulta = useDados<ParecerCompleto>(`/pareceres/${encodeURIComponent(id)}`);
  if (consulta.estado !== "pronto") {
    return (
      <>
        <CabecalhoPagina titulo="Parecer" />
        <div className="conteudo">
          {consulta.estado === "carregando" ? (
            <Carregando texto="Abrindo o parecer" />
          ) : consulta.status !== 404 ? (
            <Erro titulo="Não foi possível abrir o parecer" detalhe={consulta.mensagem} />
          ) : (
            <Vazio titulo="Parecer não encontrado">
              <BotaoLink href="/pareceres" variante="contorno">Ver todos os pareceres</BotaoLink>
            </Vazio>
          )}
        </div>
      </>
    );
  }
  return <ParecerAberto p={consulta.dados} />;
}

function ParecerAberto({ p }: { p: ParecerCompleto }) {
  const id = p.id;
  const { erro, enviando, comecar } = useComecarWorkflow();
  const lido = lerParecer(p.conteudo_md);
  const barras = barrasDoResultado(lido.resultado);
  const s = situacaoDoParecer(p);
  const pct = percentualDaValidade(p.aprovado_em, p.validade, new Date());
  const itens = (lista: readonly { rotulo: string; valor?: string | null }[]) => (
    <ul className="lista-simples">
      {lista.map((i) => (
        <li key={i.rotulo}>
          {i.rotulo}
          {i.valor ? `: ${i.valor}` : ""}
        </li>
      ))}
    </ul>
  );
  return (
    <>
      <title>{`${p.titulo} · Agentico`}</title>
      {p.estado === "revisar" ? (
        <p role="status" className="aviso-revisar">
          Uma regra usada nesta análise mudou. Revise antes de usar com o cliente.
        </p>
      ) : null}
      <CabecalhoPagina titulo={p.titulo} trilha={[{ rotulo: "Pareceres", href: "/pareceres" }, { rotulo: p.cliente_nome, href: `/clientes/${p.cliente_id}` }, { rotulo: p.titulo }]}>
        {lido.conclusao ? <p className="parecer-conclusao">{lido.conclusao}</p> : null}
      </CabecalhoPagina>
      <div className={lido.temEstrutura ? "parecer parecer-em-blocos" : "parecer"}>
        <div className="parecer-corpo conteudo">
          <Abas
            rotulo="Parecer"
            parametro="ver"
            abas={[
              {
                id: "resultado",
                rotulo: "Resultado",
                conteudo: (
                  <>
                    {!lido.temEstrutura ? <p className="nota">Este parecer não segue o modelo em blocos. Veja o texto completo na aba Arquivo .md.</p> : null}
                    {barras.length > 0 ? (
                      <>
                        <BarrasHorizontais barras={barras} />
                        <p className="nota">Valores do parecer aprovado, sem recálculo.</p>
                      </>
                    ) : lido.resultado.length > 0 ? (
                      itens(lido.resultado)
                    ) : null}
                    {lido.outras.map((o) => (
                      <Secao key={o.titulo} titulo={o.titulo}>{itens(o.itens)}</Secao>
                    ))}
                  </>
                ),
              },
              {
                id: "premissas",
                rotulo: "Premissas e condições",
                conteudo: (
                  <>
                    <Secao titulo="Premissas">{lido.premissas.length > 0 ? itens(lido.premissas) : <p className="nota">Nenhuma premissa registrada.</p>}</Secao>
                    {lido.condicoes.length > 0 ? (
                      <Secao titulo="O que muda o resultado">{itens(lido.condicoes.map((c) => ({ rotulo: c })))}</Secao>
                    ) : null}
                  </>
                ),
              },
              {
                id: "fontes",
                rotulo: "Fontes e regras",
                conteudo: (
                  <>
                    <Secao titulo="Fontes">{itens(p.fontes.map((x) => ({ rotulo: x })))}</Secao>
                    <Secao titulo="Versão das regras">
                      <ul className="lista-simples">
                        {p.regras.length ? p.regras.map((r) => <li key={r.versao}>{rotuloDaRegra(r)}</li>) : <li>Nenhuma regra registrada</li>}
                      </ul>
                    </Secao>
                  </>
                ),
              },
              {
                id: "md",
                rotulo: "Arquivo .md",
                conteudo: (
                  <pre className="parecer-md" tabIndex={0} aria-label="Conteúdo do arquivo .md">
                    {p.conteudo_md}
                  </pre>
                ),
              },
            ]}
          />
        </div>
        <aside className="parecer-lateral" aria-label="Sobre esta análise">
          <div>
            <Selo tom={s.tom}>
              {s.tom === "ok" && p.aprovado_em ? `Aprovado em ${dataPorExtenso(p.aprovado_em)}` : s.rotulo}
              {s.tom !== "ok" && s.tom !== "antigo" && p.aprovado_em ? ` · aprovado em ${dataPorExtenso(p.aprovado_em)}` : ""}
            </Selo>
          </div>
          <div>
            <h2>Validade</h2>
            {pct !== null ? (
              <div className="validade" role="img" aria-label={`${pct}% do prazo de validade já passou`}>
                <div style={{ width: `${pct}%` }} />
              </div>
            ) : null}
            <p className="nota">{textoDaValidade(p.validade, p.vencido)}</p>
          </div>
          <div>
            <h2>Aprovador</h2>
            <p>{p.aprovador ?? "—"}</p>
          </div>
          {p.versoes.length > 1 ? (
            <div>
              <h2>Versões</h2>
              <ul className="lista-simples">
                {p.versoes.map((v) => (
                  <li key={v.id}>{v.id === p.id ? `Versão ${v.versao} (esta)` : <Link to={`/pareceres/${v.id}`}>Versão {v.versao}</Link>} · {v.estado === "substituido" ? "substituída" : v.estado}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <div className="grupo" style={{ flexDirection: "column", marginTop: 6 }}>
            <Button asChild><a href={`/api/pareceres/${id}/cliente`} target="_blank" rel="noreferrer">Abrir versão do cliente</a></Button>
            <Button asChild variant="outline"><a href={`/api/pareceres/${id}/arquivo`}>Baixar .md</a></Button>
            <BotaoLink href={`/assistente?cliente=${p.cliente_id}`} variante="contorno">Perguntar ao assistente</BotaoLink>
            <Botao variante="contorno" disabled={enviando} onClick={() => void comecar("simulacao", p.cliente_id)}>Refazer simulação</Botao>
            {erro ? <p role="alert" className="campo-erro">{erro}</p> : null}
          </div>
        </aside>
      </div>
    </>
  );
}
