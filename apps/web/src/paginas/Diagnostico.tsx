import { Acoes } from "@/components/Acoes";
import { Abas } from "@/components/Abas";
import { Passos } from "@/components/Passos";
import { useState, type FormEvent } from "react";
import { Anotacoes, DeOndeVeio } from "@/components/Andamento";
import { BarraDivergente } from "@/components/BarraDivergente";
import { Botao, BotaoLink } from "@/components/Botao";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { nomeDoPeriodo, REGIMES } from "@/lib/clientes";
import {
  abertas,
  COMPRADORES,
  CONFIANCAS,
  etapaAtual,
  etapaDe,
  impactoDe,
  maiorValor,
  mover,
  numerosLegiveis,
  ordemDe,
  prazoPorExtenso,
  SITUACOES_DO_CLIENTE,
  tituloDasPerguntas,
  valorComSinal,
  type Impacto,
} from "@/lib/diagnostico";
import { contar } from "@/lib/importarClientes";
import { useAcao, useAcompanhar, type Acao } from "@/lib/useAcao";
import { dataEHora, DECISOES, SITUACOES, type Andamento, type PerguntaDoAndamento } from "@/lib/workflows";

type Props = { a: Andamento; acao: Acao; ocupado: boolean; ir: (etapa: number) => void };

const NOMES_DOS_REGIMES: Record<string, string> = { ...REGIMES, nao_informado: "Não informado" };

/** O que a etapa do agente está fazendo, ou o que deu errado nela. */
function SituacaoDaEtapa({ a, numero }: { a: Andamento; numero: number }) {
  const e = etapaDe(a, numero);
  if (e.estado === "em_execucao") return <p className="nota" role="status">O agente está trabalhando nesta etapa. Pode sair da página: o andamento fica salvo.</p>;
  if (e.estado === "falhou") return <p className="campo-erro" role="alert">{e.erro}</p>;
  if (e.estado === "aguardando_dados") {
    return <ul className="lista-simples" aria-label="O que falta">{(e.resultado.pendencias ?? []).map((p) => <li key={p}>{p}</li>)}</ul>;
  }
  return null;
}

function EtapaClientes({ a, acao, ocupado, ir }: Props) {
  const e = etapaDe(a, 1);
  const pronta = e.estado === "concluida";
  const total = Number(e.resultado.clientes ?? 0);
  const regimes = (e.resultado.regimes ?? {}) as Record<string, number>;
  const rodar = () => acao(`/workflows/${a.id}/etapas/1/executar`);
  return (
    <Secao titulo={pronta ? contar(total, "cliente na carteira", "clientes na carteira") : "Quem está na carteira"}>
      <p className="nota">O app usa os clientes já importados do Domínio. Você não digita a lista.</p>
      <SituacaoDaEtapa a={a} numero={1} />
      {pronta ? (
        <ul className="regimes" aria-label="Clientes por regime">
          {Object.entries(regimes).sort((x, y) => y[1] - x[1]).map(([regime, n]) => (
            <li key={regime}>
              <span>{NOMES_DOS_REGIMES[regime] ?? regime}</span>
              <strong>{n}</strong>
            </li>
          ))}
        </ul>
      ) : null}
      <Acoes>
        <BotaoLink href="/clientes/importar" variante="contorno">Adicionar clientes do Domínio</BotaoLink>
        <BotaoLink href="/workflows" variante="contorno">Sair e continuar depois</BotaoLink>
        {a.estado === "aprovado" || e.estado === "em_execucao" ? null : (
          <Botao variante={pronta ? "contorno" : "principal"} disabled={ocupado} onClick={() => void rodar()}>
            {pronta ? "Atualizar a lista" : "Reunir os dados"}
          </Botao>
        )}
        {pronta ? <Botao onClick={() => ir(2)}>Continuar para Completar</Botao> : null}
      </Acoes>
    </Secao>
  );
}

function PerguntaDaCarteira({ a, p, acao, ocupado }: { a: Andamento; p: PerguntaDoAndamento; acao: Acao; ocupado: boolean }) {
  const enviar = (resposta: string) => acao(`/workflows/${a.id}/perguntas/${p.chave}`, { resposta });
  const id = `p-${p.chave}`;
  const opcoes = p.formato === "comprador" ? COMPRADORES : p.formato === "regime" ? REGIMES : null;
  if (opcoes) {
    return (
      <li className="pergunta">
        <span id={id}>{p.rotulo}</span>
        <select className="escolha" aria-labelledby={id} value={p.resposta ?? ""} disabled={ocupado} onChange={(e) => void enviar(e.target.value)}>
          <option value="" disabled>
            Escolha
          </option>
          {Object.entries(opcoes).map(([valor, nome]) => (
            <option key={valor} value={valor}>
              {nome}
            </option>
          ))}
        </select>
      </li>
    );
  }
  return (
    <li className="pergunta">
      <form
        className="formulario"
        onSubmit={(e: FormEvent<HTMLFormElement>) => {
          e.preventDefault();
          void enviar(String(new FormData(e.currentTarget).get("resposta") ?? ""));
        }}
      >
        <label htmlFor={id}>{p.rotulo}</label>
        <input id={id} name="resposta" type="month" placeholder="AAAA-MM" defaultValue={p.resposta ?? ""} required />
        <Acoes><Botao type="submit" disabled={ocupado}>Salvar período</Botao></Acoes>
      </form>
    </li>
  );
}

function EtapaCompletar({ a, acao, ocupado, ir }: Props) {
  if (etapaDe(a, 1).estado !== "concluida") return <Secao titulo="Completar"><p className="nota">Reúna antes os dados da carteira, na etapa Clientes.</p></Secao>;
  const faltam = abertas(a).length;
  const calculado = etapaDe(a, 3).estado === "concluida";
  async function calcular() {
    if (etapaDe(a, 2).estado !== "concluida" && !(await acao(`/workflows/${a.id}/etapas/2/concluir`))) return;
    if (calculado || (await acao(`/workflows/${a.id}/etapas/3/executar`))) ir(3);
  }
  return (
    <Secao titulo={tituloDasPerguntas(faltam)}>
      <p className="nota">O impacto muda muito conforme quem compra do cliente. Responda só o que o cadastro e as notas não mostraram.</p>
      {a.estado === "aprovado" ? <p className="nota">Mudar uma resposta agora tira a aprovação e pede outro cálculo.</p> : null}
      <ul className="perguntas perguntas-carteira">
        {[...a.perguntas].sort((x, y) => Number(y.formato === "mes") - Number(x.formato === "mes") || x.rotulo.localeCompare(y.rotulo)).map((p) => (
          <PerguntaDaCarteira key={p.chave} a={a} p={p} acao={acao} ocupado={ocupado} />
        ))}
      </ul>
      <Acoes voltar={<Botao variante="contorno" onClick={() => ir(1)}>Voltar</Botao>}>
        <BotaoLink href="/workflows" variante="contorno">Sair e continuar depois</BotaoLink>
        <Botao disabled={ocupado || faltam > 0} onClick={() => void calcular()}>{calculado ? "Continuar para Impacto" : "Calcular o impacto"}</Botao>
      </Acoes>
    </Secao>
  );
}

function ImpactoDoCliente({ c, maximo }: { c: Impacto; maximo: number }) {
  const s = SITUACOES_DO_CLIENTE[c.situacao];
  return (
    <li className="impacto">
      <div className="impacto-linha">
        <strong className="impacto-nome">{c.nome}</strong>
        {c.valor !== null ? (
          <span className="impacto-barra"><BarraDivergente valor={Number(c.valor)} maximo={maximo} descricao={`${c.nome}: ${valorComSinal(c.valor)} no semestre`} /></span>
        ) : null}
        <span className="impacto-valor">{valorComSinal(c.valor)}</span>
        <span className="impacto-prazo">{prazoPorExtenso(c)}</span>
      </div>
      <p><Selo tom={s.tom}>{s.rotulo}</Selo> {c.motivo}</p>
      {c.confianca ? (
        <details>
          <summary>Estimativa · confiança {CONFIANCAS[c.confianca].toLowerCase()} · como foi feita<span className="so-leitor">, {c.nome}</span></summary>
          <ul className="lista-simples">{c.ressalvas.map((r) => <li key={r}>{r}</li>)}</ul>
          <ol className="memoria">
            {c.memoria.map((m, i) => <li key={i}>{m.descricao}: {numerosLegiveis(m.formula)} = <strong>{numerosLegiveis(m.valor)}</strong></li>)}
          </ol>
        </details>
      ) : null}
    </li>
  );
}

function EtapaImpacto({ a, acao, ocupado, ir }: Props) {
  const r = impactoDe(a);
  const rodar = () => acao(`/workflows/${a.id}/etapas/3/executar`);
  if (!r) {
    return (
      <Secao titulo="Impacto">
        <SituacaoDaEtapa a={a} numero={3} />
        {etapaDe(a, 2).estado !== "concluida" ? (
          <p className="nota">Complete antes as respostas, na etapa Completar.</p>
        ) : etapaDe(a, 3).estado === "em_execucao" ? null : (
          <>
            <p className="nota">Os dados mudaram ou o cálculo ainda não foi feito.</p>
            <Acoes voltar={<Botao variante="contorno" onClick={() => ir(2)}>Voltar</Botao>}><Botao disabled={ocupado} onClick={() => void rodar()}>Calcular o impacto</Botao></Acoes>
          </>
        )}
      </Secao>
    );
  }
  const maximo = maiorValor(r.clientes);
  return (
    <Secao titulo="Quem precisa de você primeiro">
      <p className="nota">
        Estimativa para seis meses a partir de {nomeDoPeriodo(r.periodo)}, em ordem de prazo e valor em jogo. Serve para escolher por quem começar; o parecer sai da simulação de cada cliente.
      </p>
      <ol className="impactos" aria-label="Impacto por cliente">{r.clientes.map((c) => <ImpactoDoCliente key={c.cliente_id} c={c} maximo={maximo} />)}</ol>
      <Acoes voltar={<Botao variante="contorno" onClick={() => ir(2)}>Voltar</Botao>}>
        <BotaoLink href="/workflows" variante="contorno">Sair e continuar depois</BotaoLink>
        {a.estado === "aprovado" ? null : <Botao variante="contorno" disabled={ocupado} onClick={() => void rodar()}>Calcular de novo</Botao>}
        <Botao onClick={() => ir(4)}>Continuar para Prioridades</Botao>
      </Acoes>
    </Secao>
  );
}

function EtapaPrioridades({ a, acao, ocupado, ir }: Props) {
  const [motivo, setMotivo] = useState("");
  const [aviso, setAviso] = useState("");
  const ordem = ordemDe(a);
  const aprovado = a.estado === "aprovado";
  const ajustada = etapaDe(a, 4).resultado.ordem !== undefined;
  if (ordem.length === 0) return <Secao titulo="Prioridades"><p className="nota">Calcule antes o impacto, na etapa Impacto.</p></Secao>;
  const ids = ordem.map((c) => c.cliente_id);
  async function trocar(i: number, passo: 1 | -1) {
    if (ocupado) return; // sem `disabled`, para o foco do teclado não se perder a cada clique
    if (await acao(`/workflows/${a.id}/ordem`, { ordem: mover(ids, i, passo) })) setAviso(`${ordem[i]!.nome} agora é ${i + 1 + passo}º`);
  }
  return (
    <Secao titulo="Por quem começar">
      <p className="nota">{aprovado ? "Esta é a ordem que a Carteira segue." : "Suba ou desça um cliente se conhecer algo que os dados não mostram."}</p>
      <p className="so-leitor" role="status">{aviso}</p>
      <ol className="empresas" aria-label="Ordem dos clientes">
        {ordem.map((c, i) => (
          <li key={c.cliente_id} className="empresa">
            <span className="posicao" aria-hidden="true">{i + 1}</span>
            <span className="prioridade-nome"><strong>{c.nome}</strong> <span className="dica">{SITUACOES_DO_CLIENTE[c.situacao].rotulo} · {prazoPorExtenso(c)}</span></span>
            {aprovado ? null : (
              <span className="grupo">
                <Botao variante="contorno" aria-disabled={i === 0} onClick={() => (i > 0 ? void trocar(i, -1) : undefined)}>Subir<span className="so-leitor"> {c.nome}</span></Botao>
                <Botao variante="contorno" aria-disabled={i === ordem.length - 1} onClick={() => (i < ordem.length - 1 ? void trocar(i, 1) : undefined)}>Descer<span className="so-leitor"> {c.nome}</span></Botao>
              </span>
            )}
          </li>
        ))}
      </ol>
      {ajustada && !aprovado ? (
        <div className="grupo">
          <span className="nota">Ordem ajustada por você.</span>
          <Botao variante="contorno" disabled={ocupado} onClick={() => void acao(`/workflows/${a.id}/ordem`, { ordem: null })}>Voltar à ordem sugerida</Botao>
        </div>
      ) : null}
      {aprovado ? (
        <>
          <p role="status" className="aviso-fonte">
            Prioridades aprovadas por {etapaDe(a, 4).concluida_por}. A Carteira segue esta ordem.
          </p>
          <Acoes voltar={<Botao variante="contorno" onClick={() => ir(3)}>Voltar</Botao>}><BotaoLink href="/">Ir para a Carteira</BotaoLink></Acoes>
          <form
            className="formulario"
            aria-label="Desfazer a aprovação"
            onSubmit={(e) => {
              e.preventDefault();
              void acao(`/workflows/${a.id}/desfazer`, { motivo }).then((ok) => ok && setMotivo(""));
            }}
          >
            <label>
              Motivo para desfazer a aprovação
              <textarea value={motivo} onChange={(e) => setMotivo(e.target.value)} rows={2} maxLength={2000} required />
            </label>
            <Acoes><Botao variante="contorno" type="submit" disabled={ocupado || !motivo.trim()}>Desfazer</Botao></Acoes>
          </form>
        </>
      ) : (
        <>
          <p className="aviso-fonte">
            Ao aprovar, a Carteira passa a seguir esta ordem.
            {a.pode_aprovar ? null : ` ${a.motivos_bloqueio.length > 0 ? a.motivos_bloqueio.join("; ") : "Só o contador responsável aprova."}`}
          </p>
          <Acoes voltar={<Botao variante="contorno" onClick={() => ir(3)}>Voltar</Botao>}>
            <BotaoLink href="/workflows" variante="contorno">Sair e continuar depois</BotaoLink>
            {a.pode_aprovar ? <Botao disabled={ocupado} onClick={() => void acao(`/workflows/${a.id}/aprovar`)}>Aprovar prioridades</Botao> : null}
          </Acoes>
        </>
      )}
      {a.decisoes.length > 0 ? (
        <ul className="lista-simples" aria-label="Registro de decisões">
          {a.decisoes.map((d, i) => <li key={i}>{DECISOES[d.decisao]} por {d.usuario} em {dataEHora(d.criado_em)}{d.comentario ? `: ${d.comentario}` : ""}</li>)}
        </ul>
      ) : null}
    </Secao>
  );
}

const TELAS = [EtapaClientes, EtapaCompletar, EtapaImpacto, EtapaPrioridades];

export function Diagnostico({ a, recarregar }: { a: Andamento; recarregar: () => void }) {
  const { executar, erro, ocupado } = useAcao(recarregar);
  const [etapa, setEtapa] = useState(() => etapaAtual(a));
  useAcompanhar(a, recarregar);
  const Conteudo = TELAS[etapa - 1]!;
  const s = SITUACOES[a.situacao];
  return (
    <>
      <title>{`${a.titulo} · Agentico`}</title>
      <CabecalhoPagina titulo={a.titulo} trilha={[{ rotulo: "Workflows", href: "/workflows" }, { rotulo: a.titulo }]}>
        <p className="cabecalho-data">Toda a carteira</p>
        <p><Selo tom={s.tom}>{s.rotulo}</Selo></p>
      </CabecalhoPagina>
      <div className="conteudo">
        {erro ? <p role="alert" className="campo-erro">{erro}</p> : null}
        <Abas
          rotulo="Diagnóstico"
          abas={[
            {
              id: "etapas",
              rotulo: "Passo a passo",
              conteudo: (
                <>
                  <Passos
                    atual={etapa - 1}
                    aoEscolher={(i) => setEtapa(i + 1)}
                    passos={a.etapas.map((e) => ({ nome: e.titulo, dica: `${e.quem === "agente" ? "Agente" : "Decisão sua"}${e.estado === "concluida" ? " · pronta" : ""}`, feito: e.estado === "concluida" }))}
                  />
                  <Conteudo a={a} acao={executar} ocupado={ocupado} ir={setEtapa} />
                </>
              ),
            },
            { id: "origem", rotulo: "De onde veio", conteudo: <DeOndeVeio a={a} /> },
            { id: "anotacoes", rotulo: "Anotações", conteudo: <Anotacoes a={a} acao={executar} ocupado={ocupado} /> },
          ]}
        />
      </div>
    </>
  );
}
