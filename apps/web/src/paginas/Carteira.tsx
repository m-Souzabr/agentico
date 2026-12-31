import { Abas } from "@/components/Abas";
import { Link, useSearchParams } from "react-router";
import { Efeito, Motivos } from "@/components/Analise";
import { BotaoLink } from "@/components/Botao";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { Filtro } from "@/components/Filtro";
import { CabecalhoPagina, Destaque, Secao } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { Tabela } from "@/components/Tabela";
import { MOTIVOS, TIPOS_DE_MOTIVO, tituloDaCarteira, type AnaliseDaCarteira } from "@/lib/analise";
import { nomeDoPeriodo, nomeDoRegime, resumoDaCarteira, type Cliente } from "@/lib/clientes";
import { useDados } from "@/lib/useDados";
import type { Listagem } from "@/lib/workflows";

function ClientesPorPrioridade({ analise }: { analise: AnaliseDaCarteira }) {
  const [parametros, setParametros] = useSearchParams();
  const filtro = TIPOS_DE_MOTIVO.find((t) => t === parametros.get("filtro"));
  const maximo = Math.max(...analise.clientes.map((c) => Math.abs(Number(c.valor ?? 0))), 1);
  const visiveis = analise.clientes.filter((c) => !filtro || c.motivos.some((m) => m.tipo === filtro));
  return (
    <>
      <p className="nota">
        Estimativa para o semestre que começa em {nomeDoPeriodo(analise.periodo)}, com os dados de hoje. Azul paga menos, laranja paga mais. O contador confirma antes de usar com o cliente.
      </p>
      <div className="grupo" role="group" aria-label="Filtrar clientes">
        <Filtro rotulo={`Todos (${analise.clientes.length})`} ativo={!filtro} aoEscolher={() => setParametros({})} />
        {TIPOS_DE_MOTIVO.filter((t) => analise.totais[t] > 0).map((t) => (
          <Filtro key={t} rotulo={`${MOTIVOS[t].filtro} (${analise.totais[t]})`} ativo={filtro === t} aoEscolher={() => setParametros({ filtro: t })} />
        ))}
      </div>
      <Tabela
        legenda="Clientes por prioridade"
        linhas={visiveis}
        chave={(c) => c.cliente_id}
        colunas={[
          { cabecalho: "Cliente", celula: (c) => <Link to={`/clientes/${c.cliente_id}`}>{c.nome}</Link> },
          { cabecalho: "Regime", celula: (c) => nomeDoRegime(c.regime) },
          { cabecalho: "Efeito no semestre", valor: true, celula: (c) => <Efeito a={c} maximo={maximo} /> },
          { cabecalho: "O que olhar", celula: (c) => <Motivos motivos={c.motivos} /> },
        ]}
      />
    </>
  );
}

export function Carteira() {
  const consulta = useDados<Cliente[]>("/clientes");
  const clientes = consulta.estado === "pronto" ? consulta.dados : [];
  const primeiro = clientes.find((c) => c.dados_faltando);
  // Se a análise ou a lista de workflows falhar, a Carteira segue com a lista simples.
  const consultaDaAnalise = useDados<AnaliseDaCarteira>("/carteira/analise");
  const analise = consultaDaAnalise.estado === "pronto" ? consultaDaAnalise.dados : null;
  const andamentos = useDados<Listagem>("/workflows");
  const aguardando = andamentos.estado === "pronto" ? andamentos.dados.andamentos.filter((a) => a.situacao === "aguardando_aprovacao") : [];
  return (
    <>
      <title>Carteira · Agentico</title>
      <CabecalhoPagina titulo={(analise && tituloDaCarteira(analise)) ?? (consulta.estado === "pronto" ? resumoDaCarteira(clientes) : "Carteira")}>
        {primeiro ? (
          <Destaque
            chamada="Comece por aqui"
            texto={`${primeiro.proximo_passo} de ${primeiro.nome}`}
            acao={<BotaoLink href={`/clientes/${primeiro.id}`} variante="escuro">Abrir cliente</BotaoLink>}
          />
        ) : null}
      </CabecalhoPagina>
      <div className="conteudo">
        <Abas
          rotulo="Carteira"
          abas={[
            {
              id: "clientes",
              rotulo: "Clientes",
              conteudo: (
                <>
        {consulta.estado === "carregando" ? (
          <Carregando texto="Carregando a carteira" />
        ) : consulta.estado === "erro" ? (
          <Erro titulo="Não foi possível carregar a carteira" detalhe={consulta.mensagem} />
        ) : clientes.length === 0 ? (
          <Vazio titulo="Nenhum cliente na carteira ainda">
            <p className="nota">Cadastre os clientes para o app mostrar o que a reforma muda para cada um.</p>
            <BotaoLink href="/clientes/importar">Importar do Domínio</BotaoLink>
            <BotaoLink href="/clientes?aba=adicionar" variante="contorno">Adicionar clientes</BotaoLink>
          </Vazio>
        ) : (
          <Secao titulo="Clientes">
            {analise ? <ClientesPorPrioridade analise={analise} /> : <Tabela
              legenda="Clientes e situação dos dados"
              linhas={clientes}
              chave={(c) => c.id}
              colunas={[
                { cabecalho: "Cliente", celula: (c) => <><Link to={`/clientes/${c.id}`}>{c.nome}</Link> {c.sem_estimativa ? <Selo tom="antigo">Sem estimativa</Selo> : null}</> },
                { cabecalho: "Regime", celula: (c) => nomeDoRegime(c.regime) },
                { cabecalho: "Próximo passo", celula: (c) => c.proximo_passo },
              ]}
            />}
            {consultaDaAnalise.estado === "erro" ? <p role="status" className="aviso-fonte">Não foi possível calcular a análise agora. A lista mostra só a situação dos dados.</p> : null}
            <div className="grupo">
              <BotaoLink href="/clientes?aba=adicionar" variante="contorno">Adicionar clientes</BotaoLink>
            </div>
          </Secao>
        )}
                </>
              ),
            },
            {
              id: "aprovacao",
              rotulo: "Aguardando aprovação",
              contador: aguardando.length,
              conteudo:
                aguardando.length > 0 ? (
                  <Secao titulo="Aguardando aprovação">
                    <ul className="linhas" aria-label="Workflows aguardando aprovação">
                      {aguardando.map((a) => (
                        <li key={a.id}>
                          <Link to={`/workflows/${a.id}`}>{a.titulo}</Link> · {a.cliente_nome ?? "toda a carteira"}
                        </li>
                      ))}
                    </ul>
                  </Secao>
                ) : (
                  <Vazio titulo="Nada esperando a sua aprovação" />
                ),
            },
          ]}
        />
      </div>
    </>
  );
}
