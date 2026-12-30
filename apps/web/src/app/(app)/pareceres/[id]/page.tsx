import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { BarrasHorizontais } from "@/components/BarrasHorizontais";
import { Erro } from "@/components/Estado";
import { Selo } from "@/components/Selo";
import { chamar, mensagemDoErro } from "@/lib/api";
import { barrasDoResultado, dataPorExtenso, lerParecer, percentualDaValidade, rotuloDaRegra, situacaoDoParecer, textoDaValidade, type ParecerCompleto } from "@/lib/pareceres";

export const metadata: Metadata = { title: "Parecer" };

export default async function PaginaDoParecer({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ ver?: string }> }) {
  const { id } = await params;
  const md = (await searchParams).ver === "md";
  if (!/^[0-9a-f-]{36}$/i.test(id)) notFound();
  const r = await chamar(`/pareceres/${id}`);
  if (r.status === 404) notFound();
  if (!r.ok) return <Erro titulo="Não foi possível abrir o parecer" detalhe={await mensagemDoErro(r)} />;
  const p = (await r.json()) as ParecerCompleto;
  const lido = lerParecer(p.conteudo_md);
  const barras = barrasDoResultado(lido.resultado);
  const s = situacaoDoParecer(p);
  const pct = percentualDaValidade(p.aprovado_em, p.validade, new Date());
  const aba = (ativa: boolean) => ({ className: `botao ${ativa ? "botao-escuro" : "botao-contorno"}`, "aria-current": ativa ? ("page" as const) : undefined });
  return (
    <>
      {p.estado === "revisar" ? (
        <p role="status" className="aviso-revisar">
          Uma regra usada nesta análise mudou. Revise antes de usar com o cliente.
        </p>
      ) : null}
      <div className="parecer-topo">
        <p className="nota">
          <Link href={`/clientes/${p.cliente_id}`}>{p.cliente_nome}</Link> / {p.titulo}
        </p>
        <nav aria-label="Formato do parecer" className="abas">
          <Link href={`/pareceres/${id}`} {...aba(!md)}>
            Visual
          </Link>
          <Link href={`/pareceres/${id}?ver=md`} {...aba(md)}>
            Arquivo .md
          </Link>
        </nav>
      </div>
      <div className="parecer">
        <div className="parecer-corpo">
          {md ? (
            <pre className="parecer-md" tabIndex={0} aria-label="Conteúdo do arquivo .md">
              {p.conteudo_md}
            </pre>
          ) : (
            <>
              <section className="parecer-heroi">
                <h1>{p.titulo}</h1>
                {lido.conclusao ? <p>{lido.conclusao}</p> : null}
              </section>
              {!lido.temEstrutura ? (
                <section className="parecer-bloco">
                  <p className="nota">Este parecer não segue o modelo em blocos. Veja o texto completo na aba Arquivo .md.</p>
                </section>
              ) : null}
              {barras.length > 0 ? (
                <section className="parecer-bloco">
                  <h2>Resultado</h2>
                  <BarrasHorizontais barras={barras} />
                  <p className="nota">Valores do parecer aprovado, sem recálculo.</p>
                </section>
              ) : lido.resultado.length > 0 ? (
                <section className="parecer-bloco">
                  <h2>Resultado</h2>
                  <ul className="lista-simples">
                    {lido.resultado.map((i) => (
                      <li key={i.rotulo}>
                        {i.rotulo}
                        {i.valor ? `: ${i.valor}` : ""}
                      </li>
                    ))}
                  </ul>
                </section>
              ) : null}
              <div className="parecer-grade">
                {lido.premissas.length > 0 ? (
                  <section className="parecer-bloco" style={{ padding: 0 }}>
                    <h2>Premissas</h2>
                    <ul className="lista-simples">
                      {lido.premissas.map((i) => (
                        <li key={i.rotulo}>
                          {i.rotulo}
                          {i.valor ? `: ${i.valor}` : ""}
                        </li>
                      ))}
                    </ul>
                  </section>
                ) : null}
                {lido.condicoes.length > 0 ? (
                  <section className="parecer-bloco" style={{ padding: 0 }}>
                    <h2>O que muda o resultado</h2>
                    <ul className="lista-simples">
                      {lido.condicoes.map((c) => (
                        <li key={c}>{c}</li>
                      ))}
                    </ul>
                  </section>
                ) : null}
              </div>
            </>
          )}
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
          <div>
            <h2>Fontes</h2>
            <ul className="lista-simples">
              {p.fontes.map((f) => (
                <li key={f}>{f}</li>
              ))}
            </ul>
          </div>
          <div>
            <h2>Versão das regras</h2>
            <ul className="lista-simples">
              {p.regras.length ? p.regras.map((r) => <li key={r.versao}>{rotuloDaRegra(r)}</li>) : <li>Nenhuma regra registrada</li>}
            </ul>
          </div>
          {p.versoes.length > 1 ? (
            <div>
              <h2>Versões</h2>
              <ul className="lista-simples">
                {p.versoes.map((v) => (
                  <li key={v.id}>{v.id === p.id ? `Versão ${v.versao} (esta)` : <Link href={`/pareceres/${v.id}`}>Versão {v.versao}</Link>} · {v.estado === "substituido" ? "substituída" : v.estado}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <div className="grupo" style={{ flexDirection: "column", marginTop: 6 }}>
            <a className="botao botao-principal" href={`/pareceres/${id}/arquivo`}>
              Baixar .md
            </a>
            <span className="botao botao-contorno" role="link" aria-disabled="true" aria-describedby="ainda-nao">
              Usar em uma conversa
            </span>
            <span className="botao botao-contorno" role="link" aria-disabled="true" aria-describedby="ainda-nao">
              Refazer simulação
            </span>
            <p id="ainda-nao" className="nota">
              Esses dois botões ficam ativos quando a conversa e o motor de cálculo entrarem.
            </p>
          </div>
        </aside>
      </div>
    </>
  );
}
