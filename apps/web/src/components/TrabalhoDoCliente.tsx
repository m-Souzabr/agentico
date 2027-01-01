import { useState, type FormEvent } from "react";
import { Acoes } from "@/components/Acoes";
import { Motivos, NumerosDaAnalise } from "@/components/Analise";
import { Botao, BotaoLink } from "@/components/Botao";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { Secao } from "@/components/Pagina";
import { NovaTarefa, TabelaDeTarefas } from "@/components/Tarefas";
import { COMPRADORES, type Analise } from "@/lib/analise";
import { REGIMES, type Cliente } from "@/lib/clientes";
import { ORIGENS, pedidoDeDocumentos, type Orientacao, type Tarefa } from "@/lib/tarefas";
import { useAcao } from "@/lib/useAcao";
import { useDados } from "@/lib/useDados";
import { dataEHora } from "@/lib/workflows";

const Falha = ({ texto }: { texto: string | null }) => (texto ? <p role="alert" className="campo-erro">{texto}</p> : null);

export function ImpactoDoCliente({ clienteId, versao }: { clienteId: string; versao: number }) {
  const consulta = useDados<Analise>(`/clientes/${clienteId}/analise`, versao);
  if (consulta.estado === "carregando") return <Carregando texto="Calculando o impacto" />;
  if (consulta.estado === "erro") return <Erro titulo="Não foi possível calcular o impacto" detalhe={consulta.mensagem} />;
  const a = consulta.dados;
  const outros = a.motivos.filter((m) => m.tipo !== "dados");
  return (
    <>
      <NumerosDaAnalise a={a} />
      {outros.length > 0 ? <Motivos motivos={outros} /> : null}
      <div className="grupo">
        <BotaoLink href={`/assistente?cliente=${clienteId}`} variante="contorno">Perguntar ao assistente</BotaoLink>
      </div>
    </>
  );
}

export function PerfilDoCliente({ c, aoMudar }: { c: Cliente; aoMudar: () => void }) {
  const { executar, erro, ocupado } = useAcao(aoMudar);
  const [salvo, setSalvo] = useState(false);
  async function enviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const dados = new FormData(e.currentTarget);
    setSalvo(false);
    setSalvo(await executar(`/clientes/${c.id}/perfil`, { regime: String(dados.get("regime")) || null, compradores: String(dados.get("compradores")) || null }));
  }
  return (
    <form className="formulario" aria-label="Perfil do cliente" onSubmit={enviar}>
      <label>
        Regime tributário
        <select name="regime" defaultValue={c.regime ?? ""}>
          <option value="">Não informado</option>
          {Object.entries(REGIMES).map(([valor, nome]) => (
            <option key={valor} value={valor}>{nome}</option>
          ))}
        </select>
      </label>
      <label>
        Quem compra deste cliente
        <select name="compradores" defaultValue={c.compradores ?? ""}>
          <option value="">Não sei</option>
          {Object.entries(COMPRADORES).map(([valor, nome]) => (
            <option key={valor} value={valor}>{nome}</option>
          ))}
        </select>
        <span className="dica">Só conta para o Simples, e só enquanto não houver notas importadas.</span>
      </label>
      <Falha texto={erro} />
      {salvo ? <p role="status" className="campo-ok">Salvo</p> : null}
      <Acoes>
        <Botao type="submit" variante="contorno" disabled={ocupado}>Salvar perfil</Botao>
      </Acoes>
    </form>
  );
}

export function TarefasDoCliente({ c }: { c: Cliente }) {
  const [versao, setVersao] = useState(0);
  const [copiado, setCopiado] = useState<string | null>(null);
  const consulta = useDados<Tarefa[]>(`/tarefas?cliente_id=${c.id}`, versao);
  const { executar, erro, ocupado } = useAcao(() => setVersao((v) => v + 1));
  if (consulta.estado === "carregando") return <Carregando texto="Conferindo o que falta" />;
  if (consulta.estado === "erro") return <Erro titulo="Não foi possível carregar as tarefas" detalhe={consulta.mensagem} />;
  const pedido = pedidoDeDocumentos(c.nome, consulta.dados);
  async function copiar(texto: string) {
    try {
      await navigator.clipboard.writeText(texto);
      setCopiado("Pedido copiado. Cole no e-mail ou na mensagem ao cliente");
    } catch {
      setCopiado("Não foi possível copiar. Selecione o texto e copie");
    }
  }
  return (
    <>
      <Falha texto={erro} />
      <Secao titulo="Tarefas do cliente">
        <div className="grupo">
          <Botao variante="contorno" disabled={ocupado || !c.regime} onClick={() => void executar(`/clientes/${c.id}/checklist`)}>Abrir o checklist de adequação</Botao>
        </div>
        {!c.regime ? <p className="nota">O checklist depende do regime. Informe o regime na Visão geral.</p> : null}
        {consulta.dados.length === 0 ? <Vazio titulo="Nenhuma tarefa deste cliente" /> : <TabelaDeTarefas tarefas={consulta.dados} acao={executar} ocupado={ocupado} comCliente={false} />}
      </Secao>
      {pedido ? (
        <Secao titulo="Pedir os documentos que faltam">
          <pre className="mensagem-pronta" tabIndex={0} aria-label="Pedido de documentos">{pedido}</pre>
          <div className="grupo">
            <Botao variante="contorno" onClick={() => void copiar(pedido)}>Copiar o pedido</Botao>
          </div>
          {copiado ? <p role="status" className="nota">{copiado}</p> : <p className="nota">O app não envia mensagens ao cliente. Copie e envie pelo seu canal.</p>}
        </Secao>
      ) : null}
      <Secao titulo="Nova tarefa">
        <NovaTarefa acao={executar} ocupado={ocupado} clienteId={c.id} />
      </Secao>
    </>
  );
}

export function OrientacoesDoCliente({ clienteId }: { clienteId: string }) {
  const [versao, setVersao] = useState(0);
  const [texto, setTexto] = useState("");
  const consulta = useDados<Orientacao[]>(`/clientes/${clienteId}/orientacoes`, versao);
  const { executar, erro, ocupado } = useAcao(() => setVersao((v) => v + 1));
  return (
    <>
      <Secao titulo="Registrar uma orientação">
        <form
          className="formulario"
          aria-label="Registrar uma orientação"
          onSubmit={async (e) => {
            e.preventDefault();
            if (await executar(`/clientes/${clienteId}/orientacoes`, { texto })) setTexto("");
          }}
        >
          <label>
            O que foi orientado ao cliente
            <textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={4} maxLength={10000} required />
            <span className="dica">Depois de registrada, não muda nem é apagada: serve de histórico.</span>
          </label>
          <Falha texto={erro} />
          <Acoes>
            <Botao type="submit" disabled={ocupado || !texto.trim()}>Registrar</Botao>
          </Acoes>
        </form>
      </Secao>
      <Secao titulo="Orientações registradas">
        {consulta.estado === "carregando" ? (
          <Carregando texto="Carregando as orientações" />
        ) : consulta.estado === "erro" ? (
          <Erro titulo="Não foi possível carregar as orientações" detalhe={consulta.mensagem} />
        ) : consulta.dados.length === 0 ? (
          <Vazio titulo="Nenhuma orientação registrada" />
        ) : (
          <ul className="noticias" aria-label="Orientações registradas">
            {consulta.dados.map((o) => (
              <li key={o.id} className="noticia">
                <p className="noticia-fonte">{dataEHora(o.criado_em)}{o.autor ? ` · ${o.autor}` : ""} · {ORIGENS[o.origem]}</p>
                <p className="texto-livre">{o.texto}</p>
              </li>
            ))}
          </ul>
        )}
      </Secao>
    </>
  );
}
