import type { Metadata } from "next";
import Link from "next/link";
import { Erro, Vazio } from "@/components/Estado";
import { CabecalhoPagina } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { chamarJson, ErroDaApi } from "@/lib/api";
import { nomeDoPeriodo } from "@/lib/clientes";
import { dataPorExtenso, situacaoDoParecer, type ParecerResumo } from "@/lib/pareceres";

export const metadata: Metadata = { title: "Pareceres" };

export default async function Pareceres({ searchParams }: { searchParams: Promise<{ busca?: string }> }) {
  const busca = ((await searchParams).busca ?? "").trim().slice(0, 100);
  let lista: ParecerResumo[] = [];
  let falha: string | null = null;
  try {
    lista = await chamarJson<ParecerResumo[]>(`/pareceres${busca ? `?busca=${encodeURIComponent(busca)}` : ""}`);
  } catch (e) {
    if (!(e instanceof ErroDaApi)) throw e;
    falha = e.message;
  }
  const revisar = lista.filter((p) => p.estado === "revisar").length;
  const titulo = revisar > 0 ? `${revisar} ${revisar === 1 ? "parecer pede" : "pareceres pedem"} revisão` : "Pareceres";
  return (
    <>
      <CabecalhoPagina titulo={titulo} />
      <div className="conteudo">
        <form role="search" className="busca" action="/pareceres">
          <label>
            <span className="so-leitor">Buscar parecer por cliente ou assunto</span>
            <input name="busca" type="search" defaultValue={busca} placeholder="Buscar por cliente ou assunto" />
          </label>
          <button type="submit" className="botao botao-contorno">
            Buscar
          </button>
        </form>
        {falha ? (
          <Erro titulo="Não foi possível carregar os pareceres" detalhe={falha} />
        ) : lista.length === 0 ? (
          <Vazio titulo={busca ? "Nenhum parecer encontrado" : "Nenhum parecer aprovado ainda"}>
            <p className="nota">{busca ? "Tente outro cliente ou assunto." : "Quando o contador responsável aprovar uma análise, ela aparece aqui, com fontes e validade."}</p>
          </Vazio>
        ) : (
          <div className="tabela-rolagem">
            <table className="tabela">
              <caption className="so-leitor">Pareceres aprovados, os que pedem revisão primeiro</caption>
              <thead>
                <tr>
                  <th scope="col">Parecer</th>
                  <th scope="col">Cliente</th>
                  <th scope="col">Competência</th>
                  <th scope="col">Situação</th>
                  <th scope="col">Validade</th>
                </tr>
              </thead>
              <tbody>
                {lista.map((p) => {
                  const s = situacaoDoParecer(p);
                  return (
                    <tr key={p.id} className={p.estado === "revisar" ? "destaque-linha" : undefined}>
                      <th scope="row">
                        <Link href={`/pareceres/${p.id}`}>{p.titulo}</Link>
                      </th>
                      <td>{p.cliente_nome}</td>
                      <td>{p.competencia ? nomeDoPeriodo(p.competencia) : "—"}</td>
                      <td>
                        <Selo tom={s.tom}>{s.rotulo}</Selo>
                      </td>
                      <td>{p.validade ? dataPorExtenso(p.validade) : "Sem validade"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
