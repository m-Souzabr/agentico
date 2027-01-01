import { Abas } from "@/components/Abas";
import { Acoes } from "@/components/Acoes";
import { Botao } from "@/components/Botao";
import { Selo } from "@/components/Selo";
import { Tabela } from "@/components/Tabela";
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { GradeDeArquivos } from "@/components/GradeDeArquivos";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { ImpactoDoCliente, OrientacoesDoCliente, PerfilDoCliente, TarefasDoCliente } from "@/components/TrabalhoDoCliente";
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { chamar, ErroDaApi } from "@/lib/api";
import { formatarCnpj } from "@/lib/cnpj";
import {
  LIMITE_ENVIO,
  LIMITE_IMPORTACAO,
  MAX_ARQUIVOS_IMPORTACAO,
  nomeDoPeriodo,
  nomeDoRegime,
  situacao,
  tamanhoLegivel,
  TIPOS,
  type Cliente as ClienteTipo,
  type GrupoDeDocumentos,
} from "@/lib/clientes";
import { descricaoDaDuplicada, resumoDaImportacao, totalDeDivergencias, type Relatorio } from "@/lib/importacao";
import { AVISO_DE_ACESSO, COMO_SALVAR, RELATORIOS_DO_DOMINIO, resumoDoEnvio, type ResultadoDoEnvio } from "@/lib/dominio";
import { dataPorExtenso } from "@/lib/pareceres";
import { useSessao } from "@/lib/sessao";
import { useComecarWorkflow } from "@/lib/useComecarWorkflow";
import { useDados } from "@/lib/useDados";
import { SITUACOES, type Listagem } from "@/lib/workflows";

const UUID = /^[0-9a-f-]{36}$/i;

/** Mensagem do envio de um arquivo, ou null se pode seguir. */
export function erroDoEnvio(arquivo: File | null, tipo: string, competencia: string): string | null {
  if (!arquivo || arquivo.size === 0) return "Escolha um arquivo";
  if (arquivo.size > LIMITE_ENVIO) return "O arquivo passa de 25 MB";
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(competencia)) return "Informe o mês no formato AAAA-MM";
  if (!(tipo in TIPOS)) return "Escolha o tipo do arquivo";
  return null;
}

/** Mensagem da importação em lote, ou null se pode seguir. */
export function erroDaImportacao(arquivos: readonly File[]): string | null {
  if (arquivos.length === 0) return "Escolha ao menos um arquivo";
  if (arquivos.length > MAX_ARQUIVOS_IMPORTACAO) return `Envie até ${MAX_ARQUIVOS_IMPORTACAO} arquivos por vez`;
  if (arquivos.reduce((n, a) => n + a.size, 0) > LIMITE_IMPORTACAO) return "Os arquivos passam de 100 MB no total. Envie em partes";
  return null;
}

/** Corre o envio e traduz a falha em mensagem; sessão vencida leva ao login. */
function useEnvio() {
  const { expirar } = useSessao();
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  async function executar(tarefa: () => Promise<void>) {
    setErro(null);
    setEnviando(true);
    try {
      await tarefa();
    } catch (e) {
      if (e instanceof ErroDaApi && e.status === 401) return expirar();
      setErro(e instanceof ErroDaApi ? e.message : "Não foi possível concluir");
    } finally {
      setEnviando(false);
    }
  }
  return { erro, setErro, enviando, executar };
}

export function ResultadoDaImportacao({ r }: { r: Relatorio }) {
  const foraDaImportacao = [
    ...r.invalidas.map((i, n) => ({ id: `r${n}`, nome: i.arquivo, recusado: true, motivo: i.motivo })),
    ...r.duplicadas.map((d, n) => ({ id: `d${n}`, nome: d.arquivo, recusado: false, motivo: descricaoDaDuplicada(d) })),
  ];
  return (
    <div role="status" className="resultado-importacao">
      <h3>{resumoDaImportacao(r)}</h3>
      {totalDeDivergencias(r) > 0 ? <p className="campo-erro">Há totais que não conferem. Veja os avisos abaixo.</p> : null}
      {foraDaImportacao.length > 0 ? (
        <GradeDeArquivos
          legenda="Arquivos que não entraram"
          arquivos={foraDaImportacao}
          chave={(a) => a.id}
          colunas={[
            { cabecalho: "Situação", celula: (a) => <Selo tom={a.recusado ? "revisar" : "antigo"}>{a.recusado ? "Recusado" : "Repetido"}</Selo> },
            { cabecalho: "Motivo", celula: (a) => a.motivo },
          ]}
        />
      ) : null}
      {r.notas_importadas.some((n) => n.divergencias.length > 0) ? (
        <section>
          <h4>Notas com totais que não conferem</h4>
          <ul className="lista-simples">
            {r.notas_importadas
              .filter((n) => n.divergencias.length > 0)
              .map((n) => (
                <li key={n.chave}>
                  <strong>Nota {n.numero}</strong> ({n.arquivo}): {n.divergencias.join("; ")}
                </li>
              ))}
          </ul>
        </section>
      ) : null}
      {r.sped.map((s) => (
        <section key={s.arquivo}>
          <h4>
            SPED {s.periodo}: {s.documentos} documentos, {s.itens} itens
          </h4>
          {s.divergencias.length + s.avisos.length > 0 ? (
            <ul className="lista-simples">
              {[...s.divergencias, ...s.avisos].map((d) => (
                <li key={d}>{d}</li>
              ))}
            </ul>
          ) : (
            <p className="nota">Os totais do arquivo conferem.</p>
          )}
        </section>
      ))}
    </div>
  );
}

function ResultadoDaLeitura({ r }: { r: ResultadoDoEnvio }) {
  return (
    <div role="status" className="resultado-importacao">
      <h3>{resumoDoEnvio(r)}</h3>
      {r.aviso ? <p className="aviso-fonte">{r.aviso}</p> : null}
      {r.conferencias.length > 0 ? (
        <ul className="lista-simples">
          {r.conferencias.map((c) => (
            <li key={c.id} className={c.ok ? "campo-ok" : "campo-erro"}>
              <span className="so-leitor">{c.ok ? "Conferiu: " : "Não conferiu: "}</span>
              {c.texto}
            </li>
          ))}
        </ul>
      ) : null}
      {r.erros.length > 0 ? (
        <Tabela
          legenda="Linhas com problema"
          linhas={r.erros}
          chave={(e) => `${e.linha}-${e.motivo}`}
          colunas={[
            { cabecalho: "Linha", numerica: true, celula: (e) => e.linha },
            { cabecalho: "O que corrigir", celula: (e) => e.motivo },
          ]}
        />
      ) : null}
    </div>
  );
}

/** XML e SPED são lidos pelo app (vários de uma vez, o mês vem do arquivo); os demais só são guardados. */
const LIDOS = "notas";
const TIPOS_DE_ENVIO: [string, string][] = [[LIDOS, "Notas (XML) ou SPED"], ...Object.entries(TIPOS).filter(([valor]) => valor !== "xml" && valor !== "sped")];

function FormularioEnvio({ clienteId, aoEnviar }: { clienteId: string; aoEnviar: () => void }) {
  const { erro, setErro, enviando, executar } = useEnvio();
  const [tipo, setTipo] = useState("");
  const [ok, setOk] = useState<string | null>(null);
  const [relatorio, setRelatorio] = useState<Relatorio | null>(null);
  const [leitura, setLeitura] = useState<ResultadoDoEnvio | null>(null);
  const emLote = tipo === LIDOS;
  const doDominio = RELATORIOS_DO_DOMINIO.includes(tipo);

  function escolherTipo(novo: string) {
    setTipo(novo);
    setErro(null);
    setOk(null);
    setRelatorio(null);
    setLeitura(null);
  }

  async function enviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const formulario = e.currentTarget;
    if (!tipo) return setErro("Escolha o tipo do arquivo");
    const campo = formulario.elements.namedItem("arquivo") as HTMLInputElement;
    const arquivos = [...(campo.files ?? [])].filter((a) => a.size > 0);
    const competencia = emLote ? "" : (formulario.elements.namedItem("competencia") as HTMLInputElement).value;
    const problema = emLote ? erroDaImportacao(arquivos) : erroDoEnvio(arquivos[0] ?? null, tipo, competencia);
    if (problema) return setErro(problema);
    const corpo = new FormData();
    if (emLote) {
      for (const a of arquivos) corpo.append("arquivos", a, a.name);
    } else {
      corpo.set("arquivo", arquivos[0]!, arquivos[0]!.name);
      corpo.set("tipo", tipo);
      corpo.set("competencia", competencia);
    }
    setOk(null);
    setRelatorio(null);
    setLeitura(null);
    await executar(async () => {
      const rota = emLote ? "importacao" : doDominio ? "dominio" : "documentos";
      const r = await chamar(`/clientes/${clienteId}/${rota}`, { method: "POST", body: corpo });
      if (emLote) setRelatorio((await r.json()) as Relatorio);
      else if (doDominio) setLeitura((await r.json()) as ResultadoDoEnvio);
      else {
        const { aviso } = (await r.json()) as { aviso?: string | null };
        setOk(aviso ?? `${arquivos[0]!.name} enviado`);
      }
      campo.value = "";
      aoEnviar();
    });
  }

  return (
    <div className="formulario" style={{ maxWidth: "none" }}>
      <form onSubmit={enviar} aria-label="Enviar arquivos" className="formulario" noValidate>
        <label>
          Tipo de arquivo
          <select name="tipo" value={tipo} onChange={(e) => escolherTipo(e.target.value)} required>
            <option value="" disabled>
              Escolha
            </option>
            {TIPOS_DE_ENVIO.map(([valor, nome]) => (
              <option key={valor} value={valor}>
                {nome}
              </option>
            ))}
          </select>
        </label>
        {tipo ? (
          <>
            <label key={emLote ? "lote" : "um"}>
              {emLote ? "Arquivos (XML, SPED .txt ou ZIP)" : "Arquivo"}
              <input name="arquivo" type="file" required multiple={emLote} accept={emLote ? ".xml,.txt,.zip" : doDominio ? ".xls,.xlsx,.txt,.csv,.pdf" : undefined} />
            </label>
            {emLote ? (
              <p className="dica">O mês vem de dentro dos arquivos. As notas precisam ter o CNPJ deste cliente, e nota já importada não é gravada de novo.</p>
            ) : (
              <label>
                Mês de referência
                <input name="competencia" type="month" required />
              </label>
            )}
            {doDominio ? (
              <>
                <p className="dica">O arquivo só é guardado se a empresa e o mês conferirem e, no balancete e no razão, débito bater com crédito. {AVISO_DE_ACESSO}</p>
                <details>
                  <summary>Como salvar no Domínio</summary>
                  <ul className="lista-simples">
                    {COMO_SALVAR.map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                </details>
              </>
            ) : null}
          </>
        ) : null}
        {erro ? (
          <p role="alert" className="campo-erro">
            {erro}
          </p>
        ) : null}
        {ok ? (
          <p role="status" className="campo-ok">
            {ok}
          </p>
        ) : null}
        <Acoes>
          <Botao type="submit" disabled={enviando}>
            {enviando ? "Enviando…" : "Enviar"}
          </Botao>
        </Acoes>
      </form>
      {relatorio ? <ResultadoDaImportacao r={relatorio} /> : null}
      {leitura ? <ResultadoDaLeitura r={leitura} /> : null}
    </div>
  );
}

/** Botão que abre o envio num diálogo. Fechar descarta o resultado; o arquivo enviado continua na grade. */
function EnviarArquivos({ clienteId, aoEnviar }: { clienteId: string; aoEnviar: () => void }) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Botao>Enviar arquivos</Botao>
      </DialogTrigger>
      <DialogContent>
        <DialogTitle>Enviar arquivos</DialogTitle>
        <FormularioEnvio clienteId={clienteId} aoEnviar={aoEnviar} />
      </DialogContent>
    </Dialog>
  );
}

function WorkflowsDoCliente({ clienteId }: { clienteId: string }) {
  const lista = useDados<Listagem>("/workflows");
  const { erro, setErro, enviando, comecar } = useComecarWorkflow();
  const [escolhido, setEscolhido] = useState("");
  if (lista.estado === "carregando") return <Carregando texto="Carregando os workflows" />;
  if (lista.estado === "erro") return <Erro titulo="Não foi possível carregar os workflows" detalhe={lista.mensagem} />;
  const deste = lista.dados.andamentos.filter((a) => a.cliente_id === clienteId);
  function enviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!escolhido) return setErro("Escolha o workflow");
    void comecar(escolhido, clienteId);
  }
  return (
    <>
      {deste.length === 0 ? (
        <p className="nota">Nenhum workflow deste cliente ainda.</p>
      ) : (
        <Tabela
          legenda="Workflows do cliente"
          linhas={deste}
          chave={(a) => a.id}
          colunas={[
            { cabecalho: "Workflow", celula: (a) => <Link to={`/workflows/${a.id}`}>{a.titulo}</Link> },
            { cabecalho: "Etapa", celula: (a) => `${a.etapa_atual} de 4: ${a.etapa_titulo}` },
            { cabecalho: "Situação", celula: (a) => <Selo tom={SITUACOES[a.situacao].tom}>{SITUACOES[a.situacao].rotulo}</Selo> },
            { cabecalho: "Salvo em", celula: (a) => dataPorExtenso(a.atualizado_em) },
          ]}
        />
      )}
      <form onSubmit={enviar} aria-label="Começar um workflow" className="busca" noValidate>
        <label>
          Novo workflow
          <select value={escolhido} onChange={(e) => setEscolhido(e.target.value)}>
            <option value="" disabled>
              Escolha
            </option>
            {lista.dados.catalogo
              .filter((w) => w.por_cliente)
              .map((w) => (
                <option key={w.id} value={w.id}>
                  {w.titulo}
                </option>
              ))}
          </select>
        </label>
        <Botao type="submit" disabled={enviando}>
          {enviando ? "Abrindo…" : "Começar"}
        </Botao>
      </form>
      {erro ? (
        <p role="alert" className="campo-erro">
          {erro}
        </p>
      ) : null}
    </>
  );
}

export function Cliente() {
  const { id = "" } = useParams();
  const [versao, setVersao] = useState(0);
  const valido = UUID.test(id);
  const cliente = useDados<ClienteTipo>(valido ? `/clientes/${id}` : "/clientes/invalido", versao);
  const arquivos = useDados<GrupoDeDocumentos[]>(`/clientes/${id}/documentos`, versao);
  const atualizar = () => setVersao((v) => v + 1);

  if (!valido || (cliente.estado === "erro" && cliente.status === 404)) {
    return (
      <>
        <title>Cliente não encontrado · Agentico</title>
        <CabecalhoPagina titulo="Cliente" />
        <div className="conteudo">
          <Vazio titulo="Cliente não encontrado" />
        </div>
      </>
    );
  }
  if (cliente.estado === "carregando") {
    return (
      <>
        <CabecalhoPagina titulo="Cliente" />
        <div className="conteudo">
          <Carregando texto="Abrindo o cliente" />
        </div>
      </>
    );
  }
  if (cliente.estado === "erro") {
    return (
      <>
        <CabecalhoPagina titulo="Cliente" />
        <div className="conteudo">
          <Erro titulo="Não foi possível abrir o cliente" detalhe={cliente.mensagem} />
        </div>
      </>
    );
  }
  const c = cliente.dados;
  return (
    <>
      <title>{`${c.nome} · Agentico`}</title>
      <CabecalhoPagina titulo={c.nome} trilha={[{ rotulo: "Clientes", href: "/clientes" }, { rotulo: c.nome }]}>
        <p className="cabecalho-data">
          {nomeDoRegime(c.regime)} · {c.cnpj ? formatarCnpj(c.cnpj) : "sem CNPJ"}
        </p>
      </CabecalhoPagina>
      <div className="conteudo">
        <Abas rotulo="Cliente" abas={[
          { id: "geral", rotulo: "Visão geral", conteudo: (<>
        <Secao titulo="Impacto estimado">
          <ImpactoDoCliente clienteId={id} versao={versao} />
        </Secao>
        <Secao titulo="Workflows">
          <WorkflowsDoCliente clienteId={id} />
        </Secao>
        <Secao titulo="Situação dos dados">
          <dl className="linhas">
            <div><dt>Balancete</dt><dd><Selo tom={c.tem_balancete ? "ok" : "revisar"}>{situacao(c.tem_balancete)}</Selo></dd></div>
            <div><dt>XML das notas</dt><dd><Selo tom={c.tem_xml ? "ok" : "revisar"}>{situacao(c.tem_xml)}</Selo></dd></div>
            <div><dt>Próximo passo</dt><dd>{c.proximo_passo}</dd></div>
          </dl>
        </Secao>
        <Secao titulo="Perfil para a análise">
          <PerfilDoCliente key={id} c={c} aoMudar={atualizar} />
        </Secao>
        <Secao titulo="Arquivos">
          <div className="grupo">
            <EnviarArquivos clienteId={id} aoEnviar={atualizar} />
          </div>
          {arquivos.estado === "carregando" ? (
            <Carregando texto="Carregando os arquivos" />
          ) : arquivos.estado === "erro" ? (
            <Erro titulo="Não foi possível listar os arquivos" detalhe={arquivos.mensagem} />
          ) : arquivos.dados.length === 0 ? (
            <Vazio titulo="Nenhum arquivo enviado">
              <p className="nota">Envie o balancete e os XML das notas para a análise começar.</p>
            </Vazio>
          ) : (
            <GradeDeArquivos
              legenda="Arquivos do cliente"
              arquivos={arquivos.dados.flatMap((g) => g.documentos.map((d) => ({ ...d, competencia: g.competencia })))}
              chave={(d) => d.id}
              href={(d) => `/api/clientes/${id}/documentos/${d.id}/arquivo`}
              colunas={[
                { cabecalho: "Tipo", celula: (d) => <Selo tom="antigo">{TIPOS[d.tipo] ?? d.tipo}</Selo> },
                { cabecalho: "Mês", celula: (d) => nomeDoPeriodo(d.competencia) },
                { cabecalho: "Tamanho", numerica: true, celula: (d) => tamanhoLegivel(d.tamanho_bytes) },
              ]}
            />
          )}
        </Secao>
          </>) },
          { id: "tarefas", rotulo: "Tarefas", conteudo: <TarefasDoCliente c={c} /> },
          { id: "orientacoes", rotulo: "Orientações", conteudo: <OrientacoesDoCliente clienteId={id} /> },
        ]} />
      </div>
    </>
  );
}
