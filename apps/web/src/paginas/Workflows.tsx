import { Botao } from "@/components/Botao";
import { Abas } from "@/components/Abas";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { Tabela } from "@/components/Tabela";
import { enviarJson, ErroDaApi } from "@/lib/api";
import type { Cliente } from "@/lib/clientes";
import { dataPorExtenso } from "@/lib/pareceres";
import { useSessao } from "@/lib/sessao";
import { useDados } from "@/lib/useDados";
import { QUEM, SITUACOES, type Listagem, type WorkflowDoCatalogo } from "@/lib/workflows";

function Comecar({ w, clientes }: { w: WorkflowDoCatalogo; clientes: readonly Cliente[] }) {
  const navegar = useNavigate();
  const { expirar } = useSessao();
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  async function enviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const cliente = w.por_cliente ? String(new FormData(e.currentTarget).get("cliente") ?? "") : "";
    if (w.por_cliente && !cliente) return setErro("Escolha o cliente");
    setErro(null);
    setEnviando(true);
    try {
      const r = (await (await enviarJson("/workflows", { workflow: w.id, cliente_id: cliente || null })).json()) as { id: string };
      navegar(`/workflows/${r.id}`);
    } catch (e) {
      if (e instanceof ErroDaApi && e.status === 401) return expirar();
      setErro(e instanceof ErroDaApi ? e.message : "Não foi possível começar");
      setEnviando(false);
    }
  }
  const idTitulo = `wf-${w.id}`;
  return (
    <li className="cartao-workflow">
      <form onSubmit={enviar} aria-labelledby={idTitulo} noValidate>
        <h3 id={idTitulo}>{w.titulo}</h3>
        <p className="nota">{w.descricao}</p>
        <ol className="mini-etapas" aria-label={`Etapas de ${w.titulo}`}>
          {w.etapas.map((e) => (
            <li key={e.numero}>
              {e.titulo} <span className="quem">({e.quem === "agente" ? "agente" : "contador"})</span>
            </li>
          ))}
        </ol>
        {w.por_cliente ? (
          <label>
            Cliente
            <select name="cliente" defaultValue="" disabled={clientes.length === 0}>
              <option value="">{clientes.length === 0 ? "Cadastre um cliente antes" : "Escolha o cliente"}</option>
              {clientes.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.nome}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {erro ? (
          <p role="alert" className="campo-erro">
            {erro}
          </p>
        ) : null}
        <Botao type="submit" disabled={enviando || (w.por_cliente && clientes.length === 0)}>
          {enviando ? "Abrindo…" : "Começar"}
          <span className="so-leitor"> {w.titulo}</span>
        </Botao>
      </form>
    </li>
  );
}

export function Workflows() {
  const lista = useDados<Listagem>("/workflows");
  const clientes = useDados<Cliente[]>("/clientes");
  const todos = lista.estado === "pronto" ? lista.dados.andamentos : [];
  const abertos = todos.filter((a) => a.situacao !== "aprovado");
  const aprovados = todos.filter((a) => a.situacao === "aprovado");
  return (
    <>
      <title>Workflows · Agentico</title>
      <CabecalhoPagina titulo="Workflows" trilha={[{ rotulo: "Workflows" }]} />
      <div className="conteudo">
        {lista.estado === "carregando" ? (
          <Carregando texto="Carregando os workflows" />
        ) : lista.estado === "erro" ? (
          <Erro titulo="Não foi possível carregar os workflows" detalhe={lista.mensagem} />
        ) : (
          <Abas
            rotulo="Workflows"
            inicial={abertos.length > 0 ? "andamento" : "comecar"}
            abas={[
              {
                id: "andamento",
                rotulo: "Em andamento",
                contador: abertos.length,
                conteudo: (
            <Secao titulo="Em andamento">
              {abertos.length === 0 ? (
                <Vazio titulo="Nenhum workflow em andamento">
                  <p className="nota">Escolha um dos cinco na aba Começar.</p>
                </Vazio>
              ) : (
                <Tabela
                  legenda="Workflows em andamento, para retomar"
                  linhas={abertos}
                  chave={(a) => a.id}
                  colunas={[
                    { cabecalho: "Workflow", celula: (a) => <Link to={`/workflows/${a.id}`}>{a.titulo}</Link> },
                    { cabecalho: "Cliente", celula: (a) => a.cliente_nome ?? "Toda a carteira" },
                    { cabecalho: "Etapa", celula: (a) => `${a.etapa_atual} de 4: ${a.etapa_titulo}` },
                    {
                      cabecalho: "Situação",
                      celula: (a) => <Selo tom={SITUACOES[a.situacao].tom}>{SITUACOES[a.situacao].rotulo}</Selo>,
                    },
                    { cabecalho: "Salvo em", celula: (a) => dataPorExtenso(a.atualizado_em) },
                  ]}
                />
              )}
            </Secao>
                ),
              },
              {
                id: "comecar",
                rotulo: "Começar",
                conteudo: (
            <Secao titulo="Começar um workflow">
              <ul className="cartoes-workflow">
                {lista.dados.catalogo.map((w) => (
                  <Comecar key={w.id} w={w} clientes={clientes.estado === "pronto" ? clientes.dados : []} />
                ))}
              </ul>
              <p className="nota">
                Cada um tem quatro etapas: {QUEM.agente.toLowerCase()} e {QUEM.contador.toLowerCase()}. A última é sempre a aprovação do contador responsável.
              </p>
            </Secao>
                ),
              },
              {
                id: "aprovados",
                rotulo: "Aprovados",
                contador: aprovados.length,
                conteudo: aprovados.length > 0 ? (
              <Secao titulo="Aprovados">
                <Tabela
                  legenda="Workflows aprovados"
                  linhas={aprovados}
                  chave={(a) => a.id}
                  colunas={[
                    { cabecalho: "Workflow", celula: (a) => <Link to={`/workflows/${a.id}`}>{a.titulo}</Link> },
                    { cabecalho: "Cliente", celula: (a) => a.cliente_nome ?? "Toda a carteira" },
                    { cabecalho: "Aprovado em", celula: (a) => dataPorExtenso(a.atualizado_em) },
                  ]}
                />
              </Secao>
                ) : (
                  <Vazio titulo="Nenhum workflow aprovado ainda" />
                ),
              },
            ]}
          />
        )}
      </div>
    </>
  );
}
