import { Abas } from "@/components/Abas";
import { Passos } from "@/components/Passos";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { Botao } from "@/components/Botao";
import { Anotacoes, DeOndeVeio } from "@/components/Andamento";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { useAcao, useAcompanhar, type Acao } from "@/lib/useAcao";
import { useDados } from "@/lib/useDados";
import {
  dataEHora,
  DECISOES,
  ESTADOS_DA_ETAPA,
  podeConcluir,
  podeExecutar,
  QUEM,
  rotuloDoBotaoExecutar,
  SITUACOES,
  type Andamento,
  type EtapaDoAndamento,
  type PerguntaDoAndamento,
} from "@/lib/workflows";
import { Diagnostico } from "./Diagnostico";

const UUID = /^[0-9a-f-]{36}$/i;

function Pergunta({ a, p, acao, ocupado }: { a: Andamento; p: PerguntaDoAndamento; acao: Acao; ocupado: boolean }) {
  const [editando, setEditando] = useState(p.resposta === null);
  async function enviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const resposta = String(new FormData(e.currentTarget).get("resposta") ?? "");
    if (await acao(`/workflows/${a.id}/perguntas/${p.chave}`, { resposta })) setEditando(false);
  }
  const id = `pergunta-${p.chave}`;
  if (!editando && p.resposta !== null) {
    return (
      <li className="pergunta">
        <span>
          {p.rotulo}: <strong>{p.formato === "regime" ? (REGIMES[p.resposta] ?? p.resposta) : p.resposta}</strong>
        </span>
        <button type="button" className="botao botao-contorno" onClick={() => setEditando(true)}>
          Alterar<span className="so-leitor"> {p.rotulo}</span>
        </button>
      </li>
    );
  }
  return (
    <li className="pergunta">
      <form onSubmit={enviar} className="formulario" aria-label={p.rotulo}>
        <label htmlFor={id}>{p.rotulo}</label>
        {p.formato === "regime" ? (
          <select id={id} name="resposta" defaultValue={p.resposta ?? ""}>
            <option value="" disabled>
              Escolha
            </option>
            {Object.entries(REGIMES).map(([valor, nome]) => (
              <option key={valor} value={valor}>
                {nome}
              </option>
            ))}
          </select>
        ) : (
          <input id={id} name="resposta" type={p.formato === "mes" ? "month" : p.formato === "data" ? "date" : "text"} defaultValue={p.resposta ?? ""} maxLength={300} required />
        )}
        <button type="submit" className="botao botao-principal" disabled={ocupado}>
          Salvar resposta
        </button>
      </form>
    </li>
  );
}

const REGIMES: Record<string, string> = { simples: "Simples Nacional", presumido: "Lucro Presumido", real: "Lucro Real" };

function EtapaItem({ a, e, acao, ocupado }: { a: Andamento; e: EtapaDoAndamento; acao: Acao; ocupado: boolean }) {
  const [nota, setNota] = useState("");
  const pendencias = e.resultado.pendencias ?? [];
  return (
    <li className={`etapa etapa-${e.estado}`} aria-current={a.etapas.find((x) => x.estado !== "concluida")?.numero === e.numero ? "step" : undefined}>
      <div className="etapa-topo">
        <span className="etapa-numero" aria-hidden="true">
          {e.numero}
        </span>
        <h3>{e.titulo}</h3>
        <span className={`quem quem-${e.quem}`}>{e.aprovacao ? "Aprovação do contador" : QUEM[e.quem]}</span>
        <span className="etapa-estado">{e.aprovacao && a.estado === "aprovado" ? "Aprovada" : e.aprovacao ? (a.situacao === "aguardando_aprovacao" ? "Aguarda sua decisão" : "Pendente") : ESTADOS_DA_ETAPA[e.estado]}</span>
      </div>
      {e.estado === "em_execucao" ? (
        <p className="nota" role="status">
          O agente está trabalhando nesta etapa. Pode sair da página: o andamento fica salvo.
        </p>
      ) : null}
      {e.erro ? (
        <p className="campo-erro" role={e.estado === "falhou" ? "alert" : undefined}>
          {e.erro}
        </p>
      ) : null}
      {pendencias.length > 0 ? (
        <ul className="lista-simples" aria-label={`O que falta na etapa ${e.numero}`}>
          {pendencias.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
      {e.concluida_em && !e.aprovacao ? (
        <p className="nota">
          Concluída em {dataEHora(e.concluida_em)}
          {e.concluida_por ? ` por ${e.concluida_por}` : ""}
          {e.nota ? `. Nota: ${e.nota}` : ""}
        </p>
      ) : null}
      {podeExecutar(a, e) ? (
        <button type="button" className="botao botao-contorno" disabled={ocupado} onClick={() => void acao(`/workflows/${a.id}/etapas/${e.numero}/executar`)}>
          {rotuloDoBotaoExecutar(e)}
          <span className="so-leitor"> etapa {e.numero}</span>
        </button>
      ) : null}
      {podeConcluir(a, e) ? (
        <form
          className="formulario"
          aria-label={`Concluir a etapa ${e.numero}`}
          onSubmit={(ev) => {
            ev.preventDefault();
            void acao(`/workflows/${a.id}/etapas/${e.numero}/concluir`, { nota });
          }}
        >
          <label>
            Nota da conferência (opcional)
            <input value={nota} onChange={(ev) => setNota(ev.target.value)} maxLength={2000} />
          </label>
          <button type="submit" className="botao botao-principal" disabled={ocupado}>
            Marcar como conferida
          </button>
        </form>
      ) : null}
    </li>
  );
}

function Aprovacao({ a, acao, ocupado }: { a: Andamento; acao: Acao; ocupado: boolean }) {
  const [texto, setTexto] = useState("");
  const aprovado = a.estado === "aprovado";
  const bloqueio = a.motivos_bloqueio;
  const ajuda = "aprovacao-motivos";
  async function com(caminho: string, campo: string) {
    if (await acao(caminho, { [campo]: texto })) setTexto("");
  }
  return (
    <Secao titulo="Aprovação do contador">
      {aprovado ? (
        <p role="status" className="aviso-fonte">
          Aprovado por {a.etapas[3]?.concluida_por}
          {a.etapas[3]?.concluida_em ? ` em ${dataEHora(a.etapas[3].concluida_em)}` : ""}. O resultado pode ser exportado.
        </p>
      ) : bloqueio.length > 0 ? (
        <div id={ajuda} className="aviso-fonte">
          <p>
            <strong>Ainda não dá para aprovar:</strong>
          </p>
          <ul className="lista-simples">
            {bloqueio.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="nota">Tudo conferido. Nada é exportado ou enviado antes da aprovação.</p>
      )}
      {a.pode_aprovar ? (
        <div className="grupo">
          <button type="button" className="botao botao-principal" disabled={ocupado} onClick={() => void acao(`/workflows/${a.id}/aprovar`)}>
            Aprovar
          </button>
        </div>
      ) : !aprovado ? (
        <div className="grupo">
          <button type="button" className="botao botao-principal" disabled aria-describedby={bloqueio.length > 0 ? ajuda : undefined}>
            Aprovar
          </button>
          {bloqueio.length === 0 ? <span className="nota">Só o contador responsável aprova.</span> : null}
        </div>
      ) : null}
      {!aprovado && a.situacao === "aguardando_aprovacao" ? (
        <form
          className="formulario"
          aria-label="Devolver para ajuste"
          onSubmit={(ev) => {
            ev.preventDefault();
            void com(`/workflows/${a.id}/devolver`, "comentario");
          }}
        >
          <label>
            Comentário para devolver o trabalho
            <textarea value={texto} onChange={(ev) => setTexto(ev.target.value)} rows={3} maxLength={2000} required />
          </label>
          <button type="submit" className="botao botao-contorno" disabled={ocupado || !texto.trim()}>
            Devolver com comentário
          </button>
        </form>
      ) : null}
      {aprovado ? (
        <form
          className="formulario"
          aria-label="Desfazer a aprovação"
          onSubmit={(ev) => {
            ev.preventDefault();
            void com(`/workflows/${a.id}/desfazer`, "motivo");
          }}
        >
          <label>
            Motivo para desfazer a aprovação
            <textarea value={texto} onChange={(ev) => setTexto(ev.target.value)} rows={3} maxLength={2000} required />
          </label>
          <button type="submit" className="botao botao-contorno" disabled={ocupado || !texto.trim()}>
            Desfazer aprovação
          </button>
        </form>
      ) : null}
      {a.decisoes.length > 0 ? (
        <>
          <h3>Registro de decisões</h3>
          <ul className="lista-simples" aria-label="Registro de decisões">
            {a.decisoes.map((d, i) => (
              <li key={i}>
                {DECISOES[d.decisao]} por {d.usuario} em {dataEHora(d.criado_em)}
                {d.comentario ? `: ${d.comentario}` : ""}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </Secao>
  );
}

function Cabecalho({ a, children }: { a: Pick<Andamento, "titulo" | "cliente_nome"> & Partial<Andamento>; children?: ReactNode }) {
  return (
    <CabecalhoPagina titulo={a.titulo} trilha={[{ rotulo: "Workflows", href: "/workflows" }, { rotulo: a.titulo }]}>
      <p className="cabecalho-data">{a.cliente_nome ?? "Toda a carteira"}</p>
      {children}
    </CabecalhoPagina>
  );
}

function Tela({ a, recarregar }: { a: Andamento; recarregar: () => void }) {
  const { executar, erro, ocupado } = useAcao(recarregar);
  useAcompanhar(a, recarregar);
  const s = SITUACOES[a.situacao];
  const atual = a.etapas.findIndex((e) => e.estado !== "concluida");
  const [passo, setPasso] = useState(() => (atual < 0 ? a.etapas.length - 1 : atual));
  const etapa = a.etapas[passo]!;
  const semResposta = a.perguntas.filter((p) => p.resposta === null).length;
  return (
    <>
      <title>{`${a.titulo} · Agentico`}</title>
      <Cabecalho a={a}>
        <p>
          <Selo tom={s.tom}>{s.rotulo}</Selo>
        </p>
      </Cabecalho>
      <div className="conteudo">
        {erro ? (
          <p role="alert" className="campo-erro">
            {erro}
          </p>
        ) : null}
        <Abas
          rotulo="Andamento"
          abas={[
            {
              id: "etapas",
              rotulo: "Passo a passo",
              conteudo: (
                <>
                  <Passos
                    atual={passo}
                    aoEscolher={setPasso}
                    passos={a.etapas.map((e) => ({ nome: e.titulo, dica: e.aprovacao ? "Aprovação" : e.quem === "agente" ? "Agente" : "Decisão sua", feito: e.estado === "concluida" }))}
                  />
                  {semResposta > 0 ? (
                    <p className="aviso-fonte">
                      O agente precisa de {semResposta === 1 ? "1 resposta" : `${semResposta} respostas`}. <Link to="?aba=perguntas">Responder</Link>
                    </p>
                  ) : null}
                  <ol className="etapas" aria-label="Etapas do workflow" start={etapa.numero}>
                    <EtapaItem key={etapa.numero} a={a} e={etapa} acao={executar} ocupado={ocupado} />
                  </ol>
                  {etapa.aprovacao ? <Aprovacao a={a} acao={executar} ocupado={ocupado} /> : null}
                  <div className="passos-rodape">
                    {passo > 0 ? <Botao variante="contorno" onClick={() => setPasso(passo - 1)}>Voltar</Botao> : <span />}
                    {passo < a.etapas.length - 1 ? <Botao variante={etapa.estado === "concluida" ? "principal" : "contorno"} onClick={() => setPasso(passo + 1)}>Próxima etapa</Botao> : null}
                  </div>
                </>
              ),
            },
            ...(a.perguntas.length > 0
              ? [{
                  id: "perguntas",
                  rotulo: "Perguntas",
                  contador: semResposta,
                  conteudo: (
                    <Secao titulo="O que o agente não achou nos arquivos">
                      <p className="nota">O agente só pergunta o que não encontrou nos arquivos do cliente. Mudar uma resposta depois de aprovado pede nova aprovação.</p>
                      <ul className="lista-simples perguntas">
                        {a.perguntas.map((p) => (
                          <Pergunta key={`${p.chave}-${p.resposta ?? ""}`} a={a} p={p} acao={executar} ocupado={ocupado} />
                        ))}
                      </ul>
                    </Secao>
                  ),
                }]
              : []),
            { id: "origem", rotulo: "De onde veio", conteudo: <DeOndeVeio a={a} /> },
            { id: "anotacoes", rotulo: "Anotações", conteudo: <Anotacoes a={a} acao={executar} ocupado={ocupado} /> },
          ]}
        />
      </div>
    </>
  );
}

export function Workflow() {
  const { id = "" } = useParams();
  const [versao, setVersao] = useState(0);
  const valido = UUID.test(id);
  const consulta = useDados<Andamento>(valido ? `/workflows/${id}` : "/workflows/invalido", versao);
  const recarregar = () => setVersao((v) => v + 1);
  if (!valido || (consulta.estado === "erro" && consulta.status === 404)) {
    return (
      <>
        <title>Workflow não encontrado · Agentico</title>
        <CabecalhoPagina titulo="Workflow" />
        <div className="conteudo">
          <Vazio titulo="Workflow não encontrado" />
        </div>
      </>
    );
  }
  if (consulta.estado === "carregando") {
    return (
      <>
        <CabecalhoPagina titulo="Workflow" />
        <div className="conteudo">
          <Carregando texto="Abrindo o workflow" />
        </div>
      </>
    );
  }
  if (consulta.estado === "erro") {
    return (
      <>
        <CabecalhoPagina titulo="Workflow" />
        <div className="conteudo">
          <Erro titulo="Não foi possível abrir o workflow" detalhe={consulta.mensagem} />
        </div>
      </>
    );
  }
  const Conteudo = consulta.dados.workflow === "diagnostico" ? Diagnostico : Tela;
  return <Conteudo key={consulta.dados.id} a={consulta.dados} recarregar={recarregar} />;
}
