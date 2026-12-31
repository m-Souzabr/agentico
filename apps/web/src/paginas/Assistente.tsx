import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { Acoes } from "@/components/Acoes";
import { Botao } from "@/components/Botao";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { enviarJson, ErroDaApi } from "@/lib/api";
import { enderecoSeguro, type Conversas, type PerguntaCompleta, type Resposta } from "@/lib/assistente";
import type { Cliente } from "@/lib/clientes";
import { useSessao } from "@/lib/sessao";
import { useAcao } from "@/lib/useAcao";
import { useDados } from "@/lib/useDados";
import { dataEHora } from "@/lib/workflows";

const INTERVALO_MS = 2000;

function RegistrarOrientacao({ clienteId, nome, r }: { clienteId: string; nome: string | null; r: Resposta }) {
  const [texto, setTexto] = useState(r.resposta);
  const [registrada, setRegistrada] = useState(false);
  const { executar, erro, ocupado } = useAcao(() => setRegistrada(true));
  if (registrada) {
    return (
      <p role="status" className="campo-ok">
        Orientação registrada. <Link to={`/clientes/${clienteId}?aba=orientacoes`}>Ver no cliente</Link>
      </p>
    );
  }
  return (
    <details>
      <summary>Registrar como orientação a {nome ?? "este cliente"}</summary>
      <form
        className="formulario"
        aria-label="Registrar como orientação"
        onSubmit={(e) => {
          e.preventDefault();
          void executar(`/clientes/${clienteId}/orientacoes`, { texto, origem: "assistente" });
        }}
      >
        <label>
          Revise o texto antes de registrar
          <textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={6} maxLength={10000} required />
        </label>
        {erro ? <p role="alert" className="campo-erro">{erro}</p> : null}
        <Acoes>
          <Botao type="submit" disabled={ocupado || !texto.trim()}>Registrar</Botao>
        </Acoes>
      </form>
    </details>
  );
}

function RespostaDoAssistente({ r }: { r: Resposta }) {
  return (
    <>
      {r.sem_fonte ? <p className="aviso-fonte"><strong>Sem fundamentação conferida.</strong> Nenhum artigo da base de leis sustenta esta resposta. Não use com o cliente sem conferir.</p> : null}
      <p className="texto-livre">{r.resposta}</p>
      {r.fundamentacao.length > 0 ? (
        <Secao titulo="Fundamentação legal">
          <ul className="noticias">
            {r.fundamentacao.map((f) => (
              <li key={f.citacao} className="noticia">
                <h3>{f.citacao}</h3>
                <p>{f.explicacao}</p>
                <details>
                  <summary>Ler o texto da lei</summary>
                  <p className="texto-livre nota">{f.texto}</p>
                </details>
                {enderecoSeguro(f.fonte_url) ? <a href={enderecoSeguro(f.fonte_url)} target="_blank" rel="noopener noreferrer">Abrir a fonte oficial<span className="so-leitor"> de {f.citacao} em outra aba</span></a> : null}
              </li>
            ))}
          </ul>
        </Secao>
      ) : null}
      {r.exemplo ? (
        <Secao titulo="Exemplo prático">
          <p className="texto-livre">{r.exemplo}</p>
        </Secao>
      ) : null}
      {r.alertas.length > 0 ? (
        <Secao titulo="O que pede análise individual">
          <ul className="lista-simples">
            {r.alertas.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </Secao>
      ) : null}
      <p className="nota">Texto escrito por IA. Confira antes de orientar o cliente.</p>
    </>
  );
}

function Conversa({ id }: { id: string }) {
  const [versao, setVersao] = useState(0);
  const consulta = useDados<PerguntaCompleta>(`/assistente/${encodeURIComponent(id)}`, versao);
  const andando = consulta.estado === "pronto" && consulta.dados.estado === "em_andamento";
  useEffect(() => {
    if (!andando) return;
    const relogio = setInterval(() => setVersao((v) => v + 1), INTERVALO_MS);
    return () => clearInterval(relogio);
  }, [andando]);
  if (consulta.estado === "carregando") return <Carregando texto="Abrindo a pergunta" />;
  if (consulta.estado === "erro") return <Erro titulo="Não foi possível abrir a pergunta" detalhe={consulta.mensagem} />;
  const p = consulta.dados;
  return (
    <section className="secao" aria-label="Resposta">
      <h2>{p.pergunta}</h2>
      <p className="nota">{dataEHora(p.criado_em)}{p.cliente_nome ? ` · sobre ${p.cliente_nome}` : ""}</p>
      {andando ? <Carregando texto="Consultando a legislação" /> : p.erro ? <Erro titulo={p.erro} /> : p.resposta ? <RespostaDoAssistente r={p.resposta} /> : null}
      {p.resposta && p.cliente_id ? <RegistrarOrientacao key={p.id} clienteId={p.cliente_id} nome={p.cliente_nome} r={p.resposta} /> : null}
    </section>
  );
}

export function Assistente() {
  const [parametros, setParametros] = useSearchParams();
  const aberta = parametros.get("pergunta");
  const [versao, setVersao] = useState(0);
  const conversas = useDados<Conversas>("/assistente", versao);
  const clientes = useDados<Cliente[]>("/clientes");
  const { expirar } = useSessao();
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const pronto = conversas.estado === "pronto" ? conversas.dados : null;

  async function perguntar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const formulario = e.currentTarget;
    const dados = new FormData(formulario);
    const pergunta = String(dados.get("pergunta") ?? "").trim();
    if (!pergunta) return setErro("Escreva a pergunta");
    setErro(null);
    setEnviando(true);
    try {
      const r = (await (await enviarJson("/assistente", { pergunta, cliente_id: String(dados.get("cliente") ?? "") || null })).json()) as { id: string };
      (formulario.elements.namedItem("pergunta") as HTMLTextAreaElement).value = "";
      setParametros({ pergunta: r.id });
      setVersao((v) => v + 1);
    } catch (falha) {
      if (falha instanceof ErroDaApi && falha.status === 401) return expirar();
      setErro(falha instanceof ErroDaApi ? falha.message : "Não foi possível enviar a pergunta");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <>
      <title>Assistente · Agentico</title>
      <CabecalhoPagina trilha={[{ rotulo: "Assistente" }]} titulo="Pergunte sobre a reforma tributária" />
      <div className="conteudo">
        {conversas.estado === "erro" ? <Erro titulo="Não foi possível abrir o assistente" detalhe={conversas.mensagem} /> : null}
        {pronto?.indisponivel ? <p role="status" className="aviso-fonte">{pronto.indisponivel}.</p> : null}
        {pronto && pronto.normas === 0 ? <p role="status" className="aviso-fonte">A base de leis está vazia: as respostas sairão sem fundamentação até as normas serem carregadas.</p> : null}
        <form className="formulario" aria-label="Fazer uma pergunta" onSubmit={perguntar} noValidate>
          <label>
            Sua pergunta
            <textarea name="pergunta" rows={3} maxLength={2000} placeholder="Ex.: meu cliente do Simples deve recolher CBS e IBS fora do DAS?" required />
          </label>
          <label>
            Sobre um cliente (opcional)
            <select key={clientes.estado} name="cliente" defaultValue={parametros.get("cliente") ?? ""}>
              <option value="">Pergunta geral</option>
              {(clientes.estado === "pronto" ? clientes.dados : []).map((c) => (
                <option key={c.id} value={c.id}>{c.nome}</option>
              ))}
            </select>
            <span className="dica">Com um cliente, a resposta usa os números já calculados dele. O nome e o CNPJ não vão para a IA.</span>
          </label>
          {erro ? <p role="alert" className="campo-erro">{erro}</p> : null}
          <Acoes>
            <Botao type="submit" disabled={enviando || !pronto || pronto.indisponivel !== null}>{enviando ? "Enviando…" : "Perguntar"}</Botao>
          </Acoes>
        </form>
        {aberta ? <Conversa key={aberta} id={aberta} /> : null}
        <Secao titulo="Perguntas do escritório">
          {conversas.estado === "carregando" ? (
            <Carregando texto="Carregando as perguntas" />
          ) : !pronto || pronto.perguntas.length === 0 ? (
            <Vazio titulo="Nenhuma pergunta ainda" />
          ) : (
            <ul className="linhas" aria-label="Perguntas do escritório">
              {pronto.perguntas.map((p) => (
                <li key={p.id}>
                  <Link to={`?pergunta=${p.id}`} aria-current={p.id === aberta ? "true" : undefined}>{p.pergunta}</Link>
                  <span className="nota">{p.cliente_nome ?? "Geral"} · {dataEHora(p.criado_em)}</span>
                </li>
              ))}
            </ul>
          )}
        </Secao>
      </div>
    </>
  );
}
