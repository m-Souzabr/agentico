import { Acoes } from "@/components/Acoes";
import { Confirmar } from "@/components/Confirmar";
import { GradeDeArquivos } from "@/components/GradeDeArquivos";
import { Passos } from "@/components/Passos";
import { useState, type ChangeEvent, type ReactNode } from "react";
import { Link } from "react-router";
import { Botao, BotaoLink } from "@/components/Botao";
import { Carregando, Erro } from "@/components/Estado";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { Tabela } from "@/components/Tabela";
import { chamar, chamarJson, ErroDaApi } from "@/lib/api";
import { nomeDoPeriodo, REGIMES, type Cliente } from "@/lib/clientes";
import { formatarCnpj } from "@/lib/cnpj";
import {
  contar,
  emReais,
  erroDosArquivos,
  escolhidas,
  ETAPAS,
  oQueFalta,
  perguntas,
  RESPOSTAS,
  situacaoDoFechamento,
  TIPOS_DE_ARQUIVO,
  tituloDasEmpresas,
  type ArquivoEnviado,
  type Campo,
  type Empresa,
  type Importacao,
  type Mes,
  type RespostaDaApi,
  type Situacao,
} from "@/lib/importarClientes";
import { useSessao } from "@/lib/sessao";
import { useDados } from "@/lib/useDados";

type Acao = (caminho: string, corpo?: unknown) => Promise<boolean>;
type PropsDaEtapa = { imp: Importacao | null; acao: Acao; enviar: (caminho: string, campo: string, arquivos: File[]) => Promise<void>; ocupado: boolean };

function NoDominio({ children }: { children: ReactNode }) {
  return (
    <div className="no-dominio">
      <h3>No Domínio</h3>
      <ol>{children}</ol>
    </div>
  );
}

function Soltar({ rotulo, dica, aceita, varios, ocupado, aoEscolher }: { rotulo: string; dica: string; aceita: string; varios?: boolean; ocupado: boolean; aoEscolher: (a: File[]) => void }) {
  const [sobre, setSobre] = useState(false);
  function escolher(e: ChangeEvent<HTMLInputElement>) {
    const arquivos = [...(e.target.files ?? [])];
    e.target.value = ""; // permite escolher o mesmo arquivo de novo
    if (arquivos.length) aoEscolher(arquivos);
  }
  return (
    <label
      className={`soltar${sobre ? " soltar-sobre" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setSobre(true);
      }}
      onDragLeave={() => setSobre(false)}
      onDrop={(e) => {
        e.preventDefault();
        setSobre(false);
        const arquivos = [...e.dataTransfer.files];
        if (!ocupado && arquivos.length) aoEscolher(varios ? arquivos : arquivos.slice(0, 1));
      }}
    >
      {ocupado ? "Lendo…" : rotulo}
      <span className="dica">{dica}</span>
      <input type="file" className="so-leitor" accept={aceita} multiple={varios} disabled={ocupado} onChange={escolher} />
    </label>
  );
}

function LinhaDaEmpresa({ e, imp, acao, ocupado }: { e: Empresa; imp: Importacao; acao: Acao; ocupado: boolean }) {
  const caminho = `/${imp.id}/empresas/${e.id}`;
  return (
    <li className={`empresa${e.escolhida ? " empresa-escolhida" : ""}`}>
      <label className="empresa-escolha">
        <input type="checkbox" checked={e.escolhida} disabled={ocupado} onChange={(ev) => void acao(caminho, { escolhida: ev.target.checked })} />
        <span>
          {e.nome}
          <span className="dica">{formatarCnpj(e.cnpj)}</span>
        </span>
      </label>
      <label>
        <span className="so-leitor">Regime de {e.nome}</span>
        <select value={e.regime ?? ""} disabled={ocupado || e.ja_na_carteira} onChange={(ev) => void acao(caminho, { regime: ev.target.value })}>
          <option value="" disabled>
            Informe o regime
          </option>
          {Object.entries(REGIMES).map(([valor, nome]) => (
            <option key={valor} value={valor}>
              {nome}
            </option>
          ))}
        </select>
      </label>
      <Selo tom={e.ja_na_carteira ? "antigo" : "ok"}>{e.ja_na_carteira ? "Já na carteira" : e.situacao && !/^ativ/i.test(e.situacao) ? e.situacao : "Nova"}</Selo>
    </li>
  );
}

function EtapaEmpresas({ imp, acao, enviar, ocupado }: PropsDaEtapa) {
  const lista = imp?.empresas ?? [];
  const visiveis = lista.filter((e) => !e.ja_na_carteira || e.meses.length > 0);
  const repetidas = lista.length - visiveis.length;
  return (
    <Secao titulo={tituloDasEmpresas(imp)}>
      <p className="nota">Um único relatório traz as empresas do escritório, com CNPJ, regime e situação. Se não tiver o relatório, siga para os balancetes: eles já trazem o nome e o CNPJ.</p>
      <div className="lado-a-lado">
        <NoDominio>
          <li>
            Abra <strong>Relatórios, Gerenciador de Relatórios</strong>.
          </li>
          <li>
            Na pasta <strong>Relação de Empresas</strong>, escolha <strong>Dados Cadastrais</strong>.
          </li>
          <li>
            Clique em <strong>Executar</strong> e salve em Excel, de preferência, ou em PDF.
          </li>
        </NoDominio>
        <Soltar rotulo="Soltar a relação de empresas" dica="Excel (.xls ou .xlsx) ou PDF" aceita=".xls,.xlsx,.pdf" ocupado={ocupado} aoEscolher={(a) => void enviar("empresas", "arquivo", a)} />
      </div>
      <p className="nota">
        <strong>Só na primeira vez:</strong> com o usuário Gerente, baixe o modelo do relatório e importe pelo botão Gerador.{" "}
        <a href="https://suporte.dominioatendimento.com/central/faces/solucao.html?codigo=11414" target="_blank" rel="noopener noreferrer">
          Ver o passo a passo do Domínio
        </a>
      </p>
      {imp && visiveis.length > 0 ? (
        <>
          <p className="nota">
            {repetidas > 0 ? `${contar(repetidas, "já está no app e não se repete", "já estão no app e não se repetem")}. ` : ""}
            Escolha quais entram agora.
          </p>
          <ul className="empresas" aria-label="Empresas para adicionar">
            {visiveis.map((e) => (
              <LinhaDaEmpresa key={e.id} e={e} imp={imp} acao={acao} ocupado={ocupado} />
            ))}
          </ul>
        </>
      ) : repetidas > 0 ? (
        <p className="nota">Todas as empresas do relatório já estão no app.</p>
      ) : null}
    </Secao>
  );
}

function LigarArquivo({ a, imp, acao, ocupado }: { a: ArquivoEnviado; imp: Importacao; acao: Acao; ocupado: boolean }) {
  const consulta = useDados<Cliente[]>("/clientes");
  const daCarteira = consulta.estado === "pronto" ? consulta.dados : [];
  const opcoes = new Map(daCarteira.filter((c) => c.cnpj).map((c) => [c.cnpj as string, c.nome]));
  for (const e of imp.empresas) opcoes.set(e.cnpj, e.nome);
  return (
    <label>
      De qual empresa é o arquivo {a.nome}?
      <select value="" disabled={ocupado} onChange={(e) => void acao(`/${imp.id}/arquivos/${a.id}/ligar`, { cnpj: e.target.value })}>
        <option value="" disabled>
          Escolha
        </option>
        {[...opcoes].map(([cnpj, nome]) => (
          <option key={cnpj} value={cnpj}>
            {nome} · {formatarCnpj(cnpj)}
          </option>
        ))}
      </select>
      <span className="dica">O arquivo não traz um CNPJ válido. Nome no arquivo: {a.empresa_no_arquivo}</span>
    </label>
  );
}

function EtapaBalancetes({ imp, acao, enviar, ocupado }: PropsDaEtapa) {
  const arquivos = imp?.arquivos ?? [];
  return (
    <Secao titulo={arquivos.length ? `${contar(arquivos.length, "arquivo lido", "arquivos lidos")}` : "Agora traga os balancetes"}>
      <p className="nota">Um arquivo por empresa e por mês. Solte todos juntos: o app lê o CNPJ e guarda cada um na pasta certa.</p>
      <div className="lado-a-lado">
        <NoDominio>
          <li>
            Em cada empresa, abra <strong>Relatórios, Balancete</strong>.
          </li>
          <li>
            Na aba <strong>Imprimir</strong>, marque <strong>Classificação</strong>.
          </li>
          <li>
            Em <strong>Opções</strong>, marque <strong>Desconsiderar zeramento</strong>. Sem isso, a receita de dezembro pode vir zerada.
          </li>
          <li>
            Clique em <strong>OK</strong> e salve em Excel ou PDF.
          </li>
        </NoDominio>
        <Soltar
          rotulo="Soltar todos os balancetes"
          dica="Balancetes em Excel ou PDF. Junte também, em PDF, o faturamento de 12 meses e, para empresas do Simples, o extrato do PGDAS-D, que traz a folha oficial."
          aceita=".xls,.xlsx,.pdf"
          varios
          ocupado={ocupado}
          aoEscolher={(a) => void enviar("arquivos", "arquivos", a)}
        />
      </div>
      {imp && arquivos.length > 0 ? (
        <GradeDeArquivos
          legenda="Arquivos lidos"
          arquivos={arquivos}
          chave={(a) => a.id}
          colunas={[
            { cabecalho: "Tipo", celula: (a) => <Selo tom="antigo">{TIPOS_DE_ARQUIVO[a.tipo]}</Selo> },
            { cabecalho: "Mês", celula: (a) => nomeDoPeriodo(a.competencia) },
            { cabecalho: "Empresa", celula: (a) => (a.empresa_id ? imp.empresas.find((e) => e.id === a.empresa_id)?.nome : <LigarArquivo a={a} imp={imp} acao={acao} ocupado={ocupado} />) },
            {
              cabecalho: "Ação",
              celula: (a) => (
                <Confirmar titulo={`Remover ${a.nome}?`} descricao="O arquivo sai desta importação. Para usá-lo de novo, envie outra vez." confirmar="Remover arquivo" ocupado={ocupado} aoConfirmar={() => void acao(`/${imp.id}/arquivos/${a.id}/remover`)}>
                  Remover<span className="so-leitor"> {a.nome}</span>
                </Confirmar>
              ),
            },
          ]}
        />
      ) : (
        <p className="nota">Cliente sem balancete entra na carteira sem estimativa.</p>
      )}
    </Secao>
  );
}

function Numero({ m, campo }: { m: Mes; campo: Campo }) {
  return (
    <span title={m.origens[campo]}>
      {emReais(m[campo])}
      {m.aproximados.includes(campo) ? <span className="dica"> aprox.</span> : null}
    </span>
  );
}

function EtapaConferir({ imp, acao, ocupado }: PropsDaEtapa) {
  const lista = escolhidas(imp);
  const linhas = lista.flatMap((e) => e.meses.map((m) => ({ e, m })));
  const duvidas = perguntas(lista);
  const abertas = duvidas.filter((d) => d.duvida.resposta === null).length;
  if (!imp || linhas.length === 0) {
    return (
      <Secao titulo="Sem balancete, sem estimativa">
        <p className="nota">Volte à etapa 2 para enviar os balancetes, ou siga e adicione os clientes só com o cadastro.</p>
      </Secao>
    );
  }
  const comAviso = linhas.filter(({ m }) => m.avisos.length > 0);
  return (
    <>
      <Secao titulo={abertas ? `${contar(abertas, "conta precisa", "contas precisam")} da sua resposta` : comAviso.length ? "Confira os avisos" : "Os números estão conferidos"}>
        <Tabela
          legenda="Receita, compras e folha por empresa e mês"
          linhas={linhas}
          chave={({ e, m }) => `${e.id}-${m.competencia}`}
          colunas={[
            { cabecalho: "Empresa", celula: ({ e }) => e.nome },
            { cabecalho: "Mês", celula: ({ m }) => nomeDoPeriodo(m.competencia) },
            { cabecalho: "Receita", numerica: true, celula: ({ m }) => <Numero m={m} campo="receita" /> },
            { cabecalho: "Compras", numerica: true, celula: ({ m }) => <Numero m={m} campo="compras" /> },
            { cabecalho: "Folha", numerica: true, celula: ({ m }) => <Numero m={m} campo="folha" /> },
            { cabecalho: "Conferência", celula: ({ m }) => <Selo tom={m.fecha === false ? "revisar" : m.fecha ? "ok" : "antigo"}>{situacaoDoFechamento(m)}</Selo> },
          ]}
        />
        <p className="nota">Aprox.: compras são as entradas do mês no estoque, porque o balancete não separa o que dá crédito. A folha é a soma das despesas com pessoal, quando não há o extrato do PGDAS-D.</p>
        {comAviso.length > 0 ? (
          <div className="aviso-fonte">
            <ul className="lista-simples" aria-label="Avisos da conferência">
              {comAviso.flatMap(({ e, m }) =>
                m.avisos.map((a) => (
                  <li key={`${e.id}-${m.competencia}-${a}`}>
                    <strong>
                      {e.nome}, {nomeDoPeriodo(m.competencia)}:
                    </strong>{" "}
                    {a}
                  </li>
                )),
              )}
            </ul>
          </div>
        ) : null}
      </Secao>
      {duvidas.length > 0 ? (
        <Secao titulo="O nome da conta não diz se é venda. O que é?">
          <p className="nota">A resposta vale também para os próximos meses da mesma empresa.</p>
          <ul className="empresas" aria-label="Contas em dúvida">
            {duvidas.map(({ empresa, duvida, total }) => (
              <li key={`${empresa.id}-${duvida.codigo}-${duvida.nome}`} className="empresa">
                <span className="empresa-escolha">
                  <span>
                    {duvida.nome}, {emReais(String(total))}
                    <span className="dica">
                      {empresa.nome} · conta {duvida.codigo}
                    </span>
                  </span>
                </span>
                <select
                  className="escolha"
                  aria-label={`O que é ${duvida.nome} de ${empresa.nome}`}
                  value={duvida.resposta ?? ""}
                  disabled={ocupado}
                  onChange={(e) => void acao(`/${imp.id}/respostas`, { empresa_id: empresa.id, codigo: duvida.codigo, nome: duvida.nome, resposta: e.target.value })}
                >
                  <option value="" disabled>
                    Escolha
                  </option>
                  {Object.entries(RESPOSTAS).map(([valor, nome]) => (
                    <option key={valor} value={valor}>
                      {nome}
                    </option>
                  ))}
                </select>
              </li>
            ))}
          </ul>
        </Secao>
      ) : null}
    </>
  );
}

function EtapaAdicionar({ imp }: PropsDaEtapa) {
  const lista = escolhidas(imp);
  const novos = lista.filter((e) => !e.ja_na_carteira).length;
  const comNumeros = lista.filter((e) => e.tem_balancete).length;
  if (!imp || imp.pendencias.length > 0) {
    return (
      <Secao titulo="Ainda falta um passo">
        <ul className="lista-simples" aria-label="O que falta antes de adicionar">
          {(imp?.pendencias ?? ["Escolha ao menos uma empresa na etapa 1."]).map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      </Secao>
    );
  }
  return (
    <Secao titulo={`${contar(lista.length, "empresa pronta", "empresas prontas")} para entrar`}>
      <div className="lado-a-lado">
        <div className="no-dominio">
          <h3>Já veio do Domínio</h3>
          <p>
            {contar(novos, "cliente novo", "clientes novos")} com cadastro. {comNumeros > 0 ? `${contar(comNumeros, "empresa", "empresas")} com balancete lido.` : "Nenhuma com balancete: o impacto aparece como sem estimativa."}
          </p>
        </div>
        <div className="no-dominio">
          <h3>Falta para a simulação completa</h3>
          <ul className="lista-simples">
            {oQueFalta(lista).map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        </div>
      </div>
      <p className="aviso-fonte">Ao confirmar, o app cria uma pasta por cliente e guarda os arquivos nela.</p>
    </Secao>
  );
}

function Adicionada({ imp, acao, ocupado, aoRecomecar }: { imp: Importacao; acao: Acao; ocupado: boolean; aoRecomecar: () => void }) {
  const lista = escolhidas(imp);
  return (
    <Secao titulo={contar(lista.length, "empresa adicionada", "empresas adicionadas")}>
      <ul className="lista-simples" role="status">
        {lista.map((e) => (
          <li key={e.id}>
            {e.cliente_id ? <Link to={`/clientes/${e.cliente_id}`}>{e.nome}</Link> : e.nome}
            {e.tem_balancete ? "" : " · sem estimativa"}
          </li>
        ))}
      </ul>
      <p className="nota">Desfazer tira da carteira quem entrou agora. Os arquivos originais continuam guardados.</p>
      <Acoes voltar={<Confirmar titulo="Desfazer a importação?" descricao="Quem entrou agora sai da carteira. Os arquivos originais continuam guardados." confirmar="Desfazer importação" ocupado={ocupado} aoConfirmar={() => void acao(`/${imp.id}/desfazer`)}>
          Desfazer
        </Confirmar>}>
        <Botao variante="contorno" onClick={aoRecomecar}>
          Importar mais
        </Botao>
        <BotaoLink href="/">Ver a carteira</BotaoLink>
      </Acoes>
    </Secao>
  );
}

const TELAS = [EtapaEmpresas, EtapaBalancetes, EtapaConferir, EtapaAdicionar];

function Assistente({ situacao }: { situacao: Situacao }) {
  const { expirar } = useSessao();
  const [imp, setImp] = useState(situacao.aberta);
  const [ultima, setUltima] = useState(situacao.ultima);
  const [etapa, setEtapa] = useState(0);
  const [erro, setErro] = useState<string | null>(null);
  const [avisos, setAvisos] = useState<string[]>([]);
  const [ocupado, setOcupado] = useState(false);

  /** Roda um pedido, guarda a importação como ficou e mostra o erro do servidor. */
  async function rodar(pedir: () => Promise<RespostaDaApi>): Promise<boolean> {
    setErro(null);
    setAvisos([]);
    setOcupado(true);
    try {
      const r = await pedir();
      setImp(r.importacao.estado === "descartada" ? null : r.importacao);
      if (r.importacao.estado === "aberta" && ultima?.id === r.importacao.id) setUltima(null);
      setAvisos([...(r.avisos ?? []), ...(r.recusados ?? []).map((x) => `${x.arquivo}: ${x.motivo}`)]);
      return true;
    } catch (e) {
      if (e instanceof ErroDaApi && e.status === 401) expirar();
      else setErro(e instanceof ErroDaApi ? e.message : "Não foi possível concluir");
      return false;
    } finally {
      setOcupado(false);
    }
  }
  const acao: Acao = (caminho, corpo) =>
    rodar(() => chamarJson<RespostaDaApi>(`/importacoes${caminho}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(corpo ?? {}) }));

  async function enviar(caminho: string, campo: string, arquivos: File[]) {
    const problema = erroDosArquivos(arquivos);
    if (problema) return setErro(problema);
    const corpo = new FormData();
    for (const a of arquivos) corpo.append(campo, a, a.name);
    await rodar(async () => {
      const id = imp?.id ?? (await chamarJson<Situacao>("/importacoes", { method: "POST" })).aberta?.id;
      return (await (await chamar(`/importacoes/${id}/${caminho}`, { method: "POST", body: corpo })).json()) as RespostaDaApi;
    });
  }

  function recomecar() {
    setUltima(imp);
    setImp(null);
    setEtapa(0);
  }

  const mensagens = (
    <div aria-live="polite" className="mensagens">
      {erro ? (
        <p role="alert" className="campo-erro">
          {erro}
        </p>
      ) : null}
      {avisos.length > 0 ? (
        <div className="aviso-fonte">
          <p>
            <strong>Confira:</strong>
          </p>
          <ul className="lista-simples" aria-label="Avisos do envio">
            {avisos.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
  if (imp?.estado === "adicionada") {
    return (
      <div className="conteudo">
        {mensagens}
        <Adicionada imp={imp} acao={acao} ocupado={ocupado} aoRecomecar={recomecar} />
      </div>
    );
  }
  const Tela = TELAS[etapa]!;
  const proxima = ETAPAS[etapa + 1];
  return (
    <div className="conteudo">
        <Passos atual={etapa} aoEscolher={setEtapa} passos={ETAPAS.map((e) => ({ nome: e.nome, dica: e.quem }))} />
        {mensagens}
        {!imp && ultima && etapa === 0 ? (
          <div className="aviso-fonte">
            <p>
              Última importação: {contar(escolhidas(ultima).length, "empresa", "empresas")}
              {ultima.adicionada_em ? ` em ${new Date(ultima.adicionada_em).toLocaleDateString("pt-BR")}` : ""}.
            </p>
            <Confirmar titulo="Desfazer a última importação?" descricao="Quem entrou nela sai da carteira. Os arquivos originais continuam guardados." confirmar="Desfazer importação" ocupado={ocupado} aoConfirmar={() => void acao(`/${ultima.id}/desfazer`)}>
              Desfazer a última importação
            </Confirmar>
          </div>
        ) : null}
        <Tela imp={imp} acao={acao} enviar={enviar} ocupado={ocupado} />
        <Acoes
          voltar={
            etapa > 0 || imp ? (
              <>
                {etapa > 0 ? (
                  <Botao variante="contorno" onClick={() => setEtapa(etapa - 1)}>
                    Voltar
                  </Botao>
                ) : null}
                {imp ? (
                  <Confirmar titulo="Descartar esta importação?" descricao="O que foi lido e respondido nela é descartado, e você começa de novo." confirmar="Descartar importação" ocupado={ocupado} aoConfirmar={() => void acao(`/${imp.id}/descartar`).then((ok) => ok && setEtapa(0))}>
                Descartar importação
              </Confirmar>
                ) : null}
              </>
            ) : null
          }
        >
          <BotaoLink href="/clientes" variante="contorno">
            Sair e continuar depois
          </BotaoLink>
          {proxima ? <Botao onClick={() => setEtapa(etapa + 1)}>Continuar para {proxima.nome}</Botao> : null}
          {!proxima && imp && imp.pendencias.length === 0 ? (
            <Botao disabled={ocupado} onClick={() => void acao(`/${imp.id}/adicionar`)}>
              Adicionar à carteira
            </Botao>
          ) : null}
        </Acoes>
    </div>
  );
}

export function ImportarClientes() {
  const consulta = useDados<Situacao>("/importacoes");
  return (
    <>
      <title>Adicionar clientes · Agentico</title>
      <CabecalhoPagina titulo="Adicionar clientes" trilha={[{ rotulo: "Clientes", href: "/clientes" }, { rotulo: "Importar do Domínio" }]} />
      {consulta.estado === "pronto" ? (
        <Assistente situacao={consulta.dados} />
      ) : (
        <div className="conteudo">
          {consulta.estado === "erro" ? <Erro titulo="Não foi possível abrir a importação" detalhe={consulta.mensagem} /> : <Carregando texto="Abrindo a importação" />}
        </div>
      )}
    </>
  );
}
