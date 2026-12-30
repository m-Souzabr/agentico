import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { enviarJson, ErroDaApi } from "@/lib/api";
import { nomeDoPeriodo, TIPOS } from "@/lib/clientes";
import { useSessao } from "@/lib/sessao";
import { useDados } from "@/lib/useDados";
import {
  algumaRodando,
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

const UUID = /^[0-9a-f-]{36}$/i;
const INTERVALO_DA_CONSULTA_MS = 2000;

type Acao = (caminho: string, corpo?: unknown) => Promise<boolean>;

/** Roda uma ação do andamento, mostra o erro do servidor e pede a tela de novo. */
function useAcao(aoMudar: () => void) {
  const { expirar } = useSessao();
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const executar: Acao = async (caminho, corpo) => {
    setErro(null);
    setOcupado(true);
    try {
      await enviarJson(caminho, corpo);
      aoMudar();
      return true;
    } catch (e) {
      if (e instanceof ErroDaApi && e.status === 401) expirar();
      else setErro(e instanceof ErroDaApi ? e.message : "Não foi possível concluir");
      return false;
    } finally {
      setOcupado(false);
    }
  };
  return { executar, erro, ocupado, limparErro: () => setErro(null) };
}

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

function DeOndeVeio({ a }: { a: Andamento }) {
  return (
    <Secao titulo="De onde veio">
      <p className="nota">Os arquivos e as regras da tabela fiscal (com a versão) que cada etapa usou.</p>
      {a.etapas
        .filter((e) => e.quem === "agente")
        .map((e) => (
          <div key={e.numero} className="origem">
            <h3>
              Etapa {e.numero}: {e.titulo}
            </h3>
            {e.estado !== "concluida" && e.arquivos.length === 0 && e.regras.length === 0 ? (
              <p className="nota">Esta etapa ainda não rodou.</p>
            ) : e.arquivos.length === 0 && e.regras.length === 0 ? (
              <p className="nota">Nenhum arquivo nem regra fiscal usados nesta etapa.</p>
            ) : (
              <>
                {e.arquivos.length > 0 ? (
                  <ul className="lista-simples" aria-label={`Arquivos usados na etapa ${e.numero}`}>
                    {e.arquivos.map((f, i) => (
                      <li key={f.id ?? i}>
                        {f.nome}
                        {f.tipo ? ` · ${TIPOS[f.tipo] ?? f.tipo}` : ""}
                        {f.competencia ? ` · ${nomeDoPeriodo(f.competencia)}` : ""}
                      </li>
                    ))}
                  </ul>
                ) : null}
                {e.regras.length > 0 ? (
                  <ul className="lista-simples" aria-label={`Regras fiscais usadas na etapa ${e.numero}`}>
                    {e.regras.map((r) => (
                      <li key={`${r.tributo}-${r.chave}`}>
                        {r.tributo} · {r.chave} · versão <code>{r.versao}</code>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="nota">Nenhuma regra fiscal usada nesta etapa.</p>
                )}
              </>
            )}
          </div>
        ))}
    </Secao>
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
    <CabecalhoPagina titulo={a.titulo}>
      <p className="cabecalho-data">{a.cliente_nome ?? "Toda a carteira"}</p>
      {children}
    </CabecalhoPagina>
  );
}

function Tela({ a, recarregar }: { a: Andamento; recarregar: () => void }) {
  const navegar = useNavigate();
  const { executar, erro, ocupado } = useAcao(recarregar);
  const [anotacoes, setAnotacoes] = useState(a.anotacoes);
  const [salvo, setSalvo] = useState(false);
  const rodando = algumaRodando(a);
  useEffect(() => {
    if (!rodando) return;
    const relogio = setInterval(recarregar, INTERVALO_DA_CONSULTA_MS);
    return () => clearInterval(relogio);
  }, [rodando, recarregar]);
  async function salvar(sair: boolean) {
    setSalvo(false);
    if (await executar(`/workflows/${a.id}/salvar`, { anotacoes })) {
      if (sair) navegar("/workflows");
      else setSalvo(true);
    }
  }
  const s = SITUACOES[a.situacao];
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
        <Secao titulo="Etapas">
          <ol className="etapas" aria-label="Etapas do workflow">
            {a.etapas.map((e) => (
              <EtapaItem key={e.numero} a={a} e={e} acao={executar} ocupado={ocupado} />
            ))}
          </ol>
        </Secao>
        {a.perguntas.length > 0 ? (
          <Secao titulo="O que o agente não achou nos arquivos">
            <p className="nota">O agente só pergunta o que não encontrou nos arquivos do cliente. Mudar uma resposta depois de aprovado pede nova aprovação.</p>
            <ul className="lista-simples perguntas">
              {a.perguntas.map((p) => (
                <Pergunta key={`${p.chave}-${p.resposta ?? ""}`} a={a} p={p} acao={executar} ocupado={ocupado} />
              ))}
            </ul>
          </Secao>
        ) : null}
        <DeOndeVeio a={a} />
        <Aprovacao a={a} acao={executar} ocupado={ocupado} />
        <Secao titulo="Anotações">
          <form
            className="formulario"
            aria-label="Anotações do andamento"
            onSubmit={(ev) => {
              ev.preventDefault();
              void salvar(false);
            }}
          >
            <label>
              Para você ou para quem continuar
              <textarea value={anotacoes} onChange={(ev) => setAnotacoes(ev.target.value)} rows={4} maxLength={5000} />
            </label>
            {salvo ? (
              <p role="status" className="campo-ok">
                Salvo
              </p>
            ) : null}
            <div className="grupo">
              <button type="submit" className="botao botao-contorno" disabled={ocupado}>
                Salvar
              </button>
              <button type="button" className="botao botao-principal" disabled={ocupado} onClick={() => void salvar(true)}>
                Salvar e sair
              </button>
            </div>
          </form>
        </Secao>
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
  return <Tela key={consulta.dados.id} a={consulta.dados} recarregar={recarregar} />;
}
