import { Acoes } from "@/components/Acoes";
import { Abas } from "@/components/Abas";
import { Botao, BotaoLink } from "@/components/Botao";
import { Selo } from "@/components/Selo";
import { useState, type FormEvent } from "react";
import { useParams } from "react-router";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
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
import { descricaoDaDuplicada, resumoDaImportacao, totalDeDivergencias, type NotaListada, type Relatorio } from "@/lib/importacao";
import { dataPorExtenso } from "@/lib/pareceres";
import { useSessao } from "@/lib/sessao";
import { useDados } from "@/lib/useDados";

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

/** Os arquivos escolhidos num campo do formulário. */
function campoDeArquivo(formulario: HTMLFormElement, nome: string): File[] {
  return [...((formulario.elements.namedItem(nome) as HTMLInputElement).files ?? [])];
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

function FormularioEnvio({ clienteId, aoEnviar }: { clienteId: string; aoEnviar: () => void }) {
  const { erro, setErro, enviando, executar } = useEnvio();
  const [ok, setOk] = useState<string | null>(null);
  async function enviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const formulario = e.currentTarget;
    const arquivo = campoDeArquivo(formulario, "arquivo")[0] ?? null;
    const tipo = (formulario.elements.namedItem("tipo") as HTMLSelectElement).value;
    const competencia = (formulario.elements.namedItem("competencia") as HTMLInputElement).value;
    setOk(null);
    const problema = erroDoEnvio(arquivo, tipo, competencia);
    if (problema) return setErro(problema);
    const dados = new FormData();
    dados.set("arquivo", arquivo!, arquivo!.name);
    dados.set("tipo", tipo);
    dados.set("competencia", competencia);
    await executar(async () => {
      await chamar(`/clientes/${clienteId}/documentos`, { method: "POST", body: dados });
      setOk(`${arquivo!.name} enviado`);
      formulario.reset();
      aoEnviar();
    });
  }
  return (
    <form onSubmit={enviar} className="formulario painel" aria-label="Enviar arquivo" noValidate>
      <label>
        Arquivo
        <input name="arquivo" type="file" required />
      </label>
      <label>
        Tipo
        <select name="tipo" defaultValue="" required>
          <option value="" disabled>
            Escolha
          </option>
          {Object.entries(TIPOS).map(([valor, nome]) => (
            <option key={valor} value={valor}>
              {nome}
            </option>
          ))}
        </select>
      </label>
      <label>
        Mês de referência
        <input name="competencia" type="month" required />
      </label>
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
          {enviando ? "Enviando…" : "Enviar arquivo"}
        </Botao>
      </Acoes>
    </form>
  );
}

export function ResultadoDaImportacao({ r }: { r: Relatorio }) {
  return (
    <div role="status" className="resultado-importacao">
      <h3>{resumoDaImportacao(r)}</h3>
      {totalDeDivergencias(r) > 0 ? <p className="campo-erro">Há totais que não conferem. Veja os avisos abaixo.</p> : null}
      {r.invalidas.length > 0 ? (
        <section>
          <h4>Arquivos recusados</h4>
          <ul className="lista-simples">
            {r.invalidas.map((i) => (
              <li key={i.arquivo}>
                <strong>{i.arquivo}</strong>: {i.motivo}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {r.duplicadas.length > 0 ? (
        <section>
          <h4>Arquivos repetidos</h4>
          <ul className="lista-simples">
            {r.duplicadas.map((d) => (
              <li key={d.arquivo}>
                <strong>{d.arquivo}</strong>: {descricaoDaDuplicada(d)}
              </li>
            ))}
          </ul>
        </section>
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

function FormularioImportacao({ clienteId, aoImportar }: { clienteId: string; aoImportar: () => void }) {
  const { erro, setErro, enviando, executar } = useEnvio();
  const [relatorio, setRelatorio] = useState<Relatorio | null>(null);
  async function enviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const formulario = e.currentTarget;
    const arquivos = campoDeArquivo(formulario, "arquivos").filter((a) => a.size > 0);
    const problema = erroDaImportacao(arquivos);
    if (problema) return setErro(problema);
    const corpo = new FormData();
    for (const a of arquivos) corpo.append("arquivos", a, a.name);
    setRelatorio(null);
    await executar(async () => {
      const r = await chamar(`/clientes/${clienteId}/importacao`, { method: "POST", body: corpo });
      setRelatorio((await r.json()) as Relatorio);
      formulario.reset();
      aoImportar();
    });
  }
  return (
    <div className="formulario painel" style={{ maxWidth: 720 }}>
      <form onSubmit={enviar} aria-label="Importar notas e SPED" className="formulario" noValidate>
        <label>
          Arquivos (XML das notas, SPED .txt ou ZIP)
          <input name="arquivos" type="file" multiple required accept=".xml,.txt,.zip" />
        </label>
        <p className="dica">As notas precisam ser deste cliente: o CNPJ dele deve ser o emitente ou o destinatário. Nota já importada não é gravada de novo.</p>
        {erro ? (
          <p role="alert" className="campo-erro">
            {erro}
          </p>
        ) : null}
        <Acoes>
          <Botao type="submit" disabled={enviando}>
            {enviando ? "Importando…" : "Importar arquivos"}
          </Botao>
        </Acoes>
      </form>
      {relatorio ? <ResultadoDaImportacao r={relatorio} /> : null}
    </div>
  );
}

export function Cliente() {
  const { id = "" } = useParams();
  const [versao, setVersao] = useState(0);
  const valido = UUID.test(id);
  const cliente = useDados<ClienteTipo>(valido ? `/clientes/${id}` : "/clientes/invalido", versao);
  const arquivos = useDados<GrupoDeDocumentos[]>(`/clientes/${id}/documentos`, versao);
  const notas = useDados<NotaListada[]>(`/clientes/${id}/notas`, versao);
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
  const lista = notas.estado === "pronto" ? notas.dados : [];
  return (
    <>
      <title>{`${c.nome} · Agentico`}</title>
      <CabecalhoPagina titulo={c.nome} trilha={[{ rotulo: "Clientes", href: "/clientes" }, { rotulo: c.nome }]}>
        <p className="cabecalho-data">
          {nomeDoRegime(c.regime)} · {c.cnpj ? formatarCnpj(c.cnpj) : "sem CNPJ"}
        </p>
      </CabecalhoPagina>
      <div className="conteudo">
        <Abas
          rotulo="Pasta do cliente"
          abas={[
            {
              id: "resumo",
              rotulo: "Resumo",
              conteudo: (
                <>
        <Secao titulo="Situação dos dados">
          <dl className="linhas">
            <div><dt>Balancete</dt><dd><Selo tom={c.tem_balancete ? "ok" : "revisar"}>{situacao(c.tem_balancete)}</Selo></dd></div>
            <div><dt>XML das notas</dt><dd><Selo tom={c.tem_xml ? "ok" : "revisar"}>{situacao(c.tem_xml)}</Selo></dd></div>
            <div><dt>Próximo passo</dt><dd>{c.proximo_passo}</dd></div>
          </dl>
          <div className="grupo">
            <BotaoLink href={`/clientes/${id}?aba=enviar`}>Enviar arquivos</BotaoLink>
          </div>
        </Secao>
                </>
              ),
            },
            {
              id: "arquivos",
              rotulo: "Arquivos",
              conteudo: (
                <>
        <Secao titulo="Arquivos por período">
          {arquivos.estado === "carregando" ? (
            <Carregando texto="Carregando os arquivos" />
          ) : arquivos.estado === "erro" ? (
            <Erro titulo="Não foi possível listar os arquivos" detalhe={arquivos.mensagem} />
          ) : arquivos.dados.length === 0 ? (
            <Vazio titulo="Nenhum arquivo enviado">
              <p className="nota">Envie o balancete e os XML das notas para a análise começar.</p>
            </Vazio>
          ) : (
            arquivos.dados.map((g) => (
              <div key={g.competencia} className="periodo">
                <h3>{nomeDoPeriodo(g.competencia)}</h3>
                <ul className="linhas">
                  {g.documentos.map((d) => (
                    <li key={d.id}>
                      <a href={`/api/clientes/${id}/documentos/${d.id}/arquivo`}>{d.nome}</a> · {TIPOS[d.tipo] ?? d.tipo} · {tamanhoLegivel(d.tamanho_bytes)}
                    </li>
                  ))}
                </ul>
              </div>
            ))
          )}
        </Secao>
                </>
              ),
            },
            {
              id: "notas",
              rotulo: "Notas fiscais",
              conteudo: (
                <>
        <Secao titulo="Notas fiscais importadas">
          {notas.estado === "erro" ? (
            <Erro titulo="Não foi possível listar as notas" detalhe={notas.mensagem} />
          ) : lista.length === 0 ? (
            <p className="nota">{notas.estado === "carregando" ? "Carregando as notas…" : "Nenhuma nota importada ainda. Envie os XML na aba Enviar arquivos."}</p>
          ) : (
            <>
              <p className="nota">
                {lista.length} {lista.length === 1 ? "nota" : "notas"}, {lista.reduce((n, x) => n + x.itens, 0)} itens
                {lista.some((n) => n.divergencias > 0) ? `, ${lista.filter((n) => n.divergencias > 0).length} com totais que não conferem` : ""}.
              </p>
              <ul className="linhas">
                {lista.slice(0, 20).map((n) => (
                  <li key={n.id}>
                    Nota {n.numero} · {dataPorExtenso(n.emissao)} · {n.itens} {n.itens === 1 ? "item" : "itens"}
                    {n.situacao !== "autorizada" ? ` · ${n.situacao.replace("_", " ")}` : ""}
                    {n.divergencias > 0 ? " · totais não conferem" : ""}
                  </li>
                ))}
              </ul>
              {lista.length > 20 ? <p className="nota">Mostrando as 20 primeiras.</p> : null}
            </>
          )}
        </Secao>
                </>
              ),
            },
            {
              id: "enviar",
              rotulo: "Enviar arquivos",
              conteudo: (
                <>
        <Secao titulo="Importar notas e SPED">
          <FormularioImportacao clienteId={id} aoImportar={atualizar} />
        </Secao>
        <Secao titulo="Enviar arquivo">
          <FormularioEnvio clienteId={id} aoEnviar={atualizar} />
        </Secao>
                </>
              ),
            },
          ]}
        />
      </div>
    </>
  );
}
