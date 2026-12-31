import { Botao } from "@/components/Botao";
import { Abas } from "@/components/Abas";
import { Link, useSearchParams } from "react-router";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { CabecalhoPagina } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { nomeDoPeriodo } from "@/lib/clientes";
import { dataPorExtenso, situacaoDoParecer, type ParecerResumo } from "@/lib/pareceres";
import { useDados } from "@/lib/useDados";

function TabelaDePareceres({ lista }: { lista: readonly ParecerResumo[] }) {
  return (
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
                  <Link to={`/pareceres/${p.id}`}>{p.titulo}</Link>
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
  );
}

export function Pareceres() {
  const [parametros, setParametros] = useSearchParams();
  const busca = (parametros.get("busca") ?? "").trim().slice(0, 100);
  const consulta = useDados<ParecerResumo[]>(`/pareceres${busca ? `?busca=${encodeURIComponent(busca)}` : ""}`);
  const lista = consulta.estado === "pronto" ? consulta.dados : [];
  function buscar(dados: FormData) {
    const termo = String(dados.get("busca") ?? "").trim();
    setParametros(termo ? { busca: termo } : {});
  }
  const revisar = lista.filter((p) => p.estado === "revisar").length;
  const titulo = revisar > 0 ? `${revisar} ${revisar === 1 ? "parecer pede" : "pareceres pedem"} revisão` : "Pareceres";
  return (
    <>
      <title>Pareceres · Agentico</title>
      <CabecalhoPagina titulo={titulo} trilha={[{ rotulo: "Pareceres" }]} />
      <div className="conteudo">
        <form key={busca} role="search" className="busca" action={buscar}>
          <label>
            <span className="so-leitor">Buscar parecer por cliente ou assunto</span>
            <input name="busca" type="search" defaultValue={busca} placeholder="Buscar por cliente ou assunto" />
          </label>
          <Botao variante="contorno" type="submit">
            Buscar
          </Botao>
        </form>
        {consulta.estado === "carregando" ? (
          <Carregando texto="Carregando os pareceres" />
        ) : consulta.estado === "erro" ? (
          <Erro titulo="Não foi possível carregar os pareceres" detalhe={consulta.mensagem} />
        ) : lista.length === 0 ? (
          <Vazio titulo={busca ? "Nenhum parecer encontrado" : "Nenhum parecer aprovado ainda"}>
            <p className="nota">{busca ? "Tente outro cliente ou assunto." : "Quando o contador responsável aprovar uma análise, ela aparece aqui, com fontes e validade."}</p>
          </Vazio>
        ) : (
          <Abas
            rotulo="Pareceres"
            abas={[
              { id: "todos", rotulo: "Todos", conteudo: <TabelaDePareceres lista={lista} /> },
              {
                id: "revisar",
                rotulo: "Pedem revisão",
                contador: revisar,
                conteudo: revisar > 0 ? <TabelaDePareceres lista={lista.filter((p) => p.estado === "revisar")} /> : <Vazio titulo="Nenhum parecer pede revisão" />,
              },
            ]}
          />
        )}
      </div>
    </>
  );
}
