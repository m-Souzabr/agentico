import { BotaoLink } from "@/components/Botao";
import { Abas } from "@/components/Abas";
import { useState, type ChangeEvent } from "react";
import { Link } from "react-router";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { Filtro } from "@/components/Filtro";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { Tabela } from "@/components/Tabela";
import { chamarJson, ErroDaApi } from "@/lib/api";
import type { Cliente } from "@/lib/clientes";
import {
  AVISO_DE_ACESSO,
  CONFERENCIAS_AUTOMATICAS,
  dataEHora,
  FORMATOS,
  frasesDaImportacao,
  INSTRUCOES,
  mesAtual,
  mesValido,
  resumoDaSituacao,
  resumoDoEnvio,
  type Formato,
  type ResultadoDoEnvio,
  type SituacaoDominio,
} from "@/lib/dominio";
import { useSessao } from "@/lib/sessao";
import { useDados } from "@/lib/useDados";

function Resultado({ r }: { r: ResultadoDoEnvio }) {
  return (
    <div className={`resultado ${r.lido ? "resultado-ok" : "resultado-erro"}`} role="status">
      <p className="resultado-titulo">{resumoDoEnvio(r)}</p>
      {r.conferencias.length ? (
        <ul className="conferencias">
          {r.conferencias.map((c) => (
            <li key={c.id} className={c.ok ? "campo-ok" : "campo-erro"}>
              <span className="so-leitor">{c.ok ? "Conferiu: " : "Não conferiu: "}</span>
              {c.texto}
            </li>
          ))}
        </ul>
      ) : null}
      {r.erros.length ? (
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

function Relatorios({ cliente, mes }: { cliente: Cliente; mes: string }) {
  const { expirar } = useSessao();
  const [versao, setVersao] = useState(0);
  const [enviando, setEnviando] = useState<string | null>(null);
  const [resultados, setResultados] = useState<Record<string, ResultadoDoEnvio>>({});
  const [falha, setFalha] = useState<string | null>(null);
  const consulta = useDados<SituacaoDominio>(`/clientes/${cliente.id}/dominio?competencia=${mes}&v=${versao}`);

  async function enviar(tipo: string, e: ChangeEvent<HTMLInputElement>) {
    const arquivo = e.target.files?.[0];
    e.target.value = "";
    if (!arquivo) return;
    const corpo = new FormData();
    corpo.set("tipo", tipo);
    corpo.set("competencia", mes);
    corpo.set("arquivo", arquivo);
    setEnviando(tipo);
    setFalha(null);
    try {
      const r = await chamarJson<ResultadoDoEnvio>(`/clientes/${cliente.id}/dominio`, { method: "POST", body: corpo });
      setResultados((antes) => ({ ...antes, [tipo]: r }));
      setVersao((v) => v + 1);
    } catch (erro) {
      if (erro instanceof ErroDaApi && erro.status === 401) return expirar();
      setFalha(erro instanceof ErroDaApi ? erro.message : "Não foi possível enviar o arquivo");
    } finally {
      setEnviando(null);
    }
  }

  if (consulta.estado === "carregando") return <Carregando texto="Carregando os relatórios" />;
  if (consulta.estado === "erro") return <Erro titulo="Não foi possível carregar os relatórios" detalhe={consulta.mensagem} />;
  const s = consulta.dados;
  return (
    <>
      <Secao titulo="Relatórios do mês">
        <p className="nota" aria-live="polite">
          {resumoDaSituacao(s)}. {frasesDaImportacao(s)}.
        </p>
        <ul className="relatorios">
          {s.relatorios.map((r) => (
            <li key={r.tipo} className="relatorio">
              <span className="relatorio-nome">
                <strong>{r.titulo}</strong>
                <span className="nota">
                  {r.lido && r.arquivo && r.importado_em ? `${r.arquivo}, enviado em ${dataEHora(r.importado_em)}` : "Ainda não enviado neste mês"}
                </span>
              </span>
              <Selo tom={r.lido ? "ok" : "revisar"}>{r.lido ? "Lido" : "Faltando"}</Selo>
              <label className="enviar">
                <span className="so-leitor">{`Enviar ${r.titulo}`}</span>
                <input
                  type="file"
                  accept=".xls,.xlsx,.txt,.csv,.pdf"
                  disabled={enviando !== null}
                  aria-label={`Enviar ${r.titulo}`}
                  onChange={(e) => void enviar(r.tipo, e)}
                />
              </label>
              {enviando === r.tipo ? <span className="nota">Lendo o arquivo…</span> : null}
              {resultados[r.tipo] ? <Resultado r={resultados[r.tipo]!} /> : null}
            </li>
          ))}
        </ul>
        {falha ? <Erro titulo="O envio falhou" detalhe={falha} /> : null}
      </Secao>
    </>
  );
}

export function Dominio() {
  const clientes = useDados<Cliente[]>("/clientes");
  const [escolhido, setEscolhido] = useState<string | null>(null);
  const [mes, setMes] = useState(mesAtual());
  const [formato, setFormato] = useState<Formato>("Excel");
  const lista = clientes.estado === "pronto" ? clientes.dados : [];
  const cliente = lista.find((c) => c.id === escolhido) ?? lista[0];
  const instrucao = INSTRUCOES[formato];
  return (
    <>
      <title>Domínio · Agentico</title>
      <CabecalhoPagina titulo="Relatórios do Domínio" trilha={[{ rotulo: "Domínio" }]}>
        <p className="cabecalho-aviso">{AVISO_DE_ACESSO}</p>
      </CabecalhoPagina>
      <div className="conteudo">
        {clientes.estado === "carregando" ? (
          <Carregando texto="Carregando os clientes" />
        ) : clientes.estado === "erro" ? (
          <Erro titulo="Não foi possível carregar os clientes" detalhe={clientes.mensagem} />
        ) : !cliente ? (
          <Vazio titulo="Cadastre um cliente para importar os relatórios">
            <p className="nota">Cada relatório do Domínio é guardado na pasta de um cliente.</p>
            <BotaoLink href="/clientes" variante="contorno">Ir para Clientes</BotaoLink>
          </Vazio>
        ) : (
          <Abas
            rotulo="Relatórios do Domínio"
            abas={[
              {
                id: "enviar",
                rotulo: "Enviar relatórios",
                conteudo: (
                  <>
            <div className="busca">
              <label>
                Cliente
                <select value={cliente.id} onChange={(e) => setEscolhido(e.target.value)}>
                  {lista.map((c) => (
                    <option key={c.id} value={c.id}>{c.nome}</option>
                  ))}
                </select>
              </label>
              <label>
                Mês
                <input type="month" value={mes} onChange={(e) => setMes(e.target.value)} />
              </label>
            </div>
            {mesValido(mes) ? <Relatorios key={`${cliente.id}-${mes}`} cliente={cliente} mes={mes} /> : <Erro titulo="Escolha o mês dos relatórios" />}
            <p className="nota"><Link to="?aba=salvar">Não sabe como gerar os arquivos? Veja como salvar no Domínio.</Link></p>
                  </>
                ),
              },
              {
                id: "salvar",
                rotulo: "Como salvar no Domínio",
                conteudo: (
            <Secao titulo="Como salvar no Domínio">
              <div className="grupo">
                {FORMATOS.map((f) => (
                  <Filtro key={f} rotulo={f} ativo={f === formato} aoEscolher={() => setFormato(f)} />
                ))}
              </div>
              <ol className="lista-simples">
                {instrucao.passos.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ol>
              {instrucao.aviso ? <p className="nota campo-erro">{instrucao.aviso}</p> : null}
            </Secao>
                ),
              },
              {
                id: "conferencias",
                rotulo: "O que o app confere",
                conteudo: (
            <Secao titulo="O que o app confere na leitura">
              <ul className="lista-simples">
                {CONFERENCIAS_AUTOMATICAS.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
              <p className="nota">Só entra na pasta do cliente o arquivo que passa em todas as conferências.</p>
            </Secao>
                ),
              },
            ]}
          />
        )}
      </div>
    </>
  );
}
