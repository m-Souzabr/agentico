import { Abas } from "@/components/Abas";
import { Link } from "react-router";
import { BotaoLink } from "@/components/Botao";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { CabecalhoPagina, Destaque, Secao } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { Tabela } from "@/components/Tabela";
import { nomeDoRegime, resumoDaCarteira, type Cliente } from "@/lib/clientes";
import { naOrdem, SITUACOES_DO_CLIENTE, valorComSinal, type Prioridades } from "@/lib/diagnostico";
import { useDados } from "@/lib/useDados";
import type { Listagem } from "@/lib/workflows";

export function Carteira() {
  const consulta = useDados<Cliente[]>("/clientes");
  // Sem diagnóstico aprovado (ou se a consulta falhar), a lista segue por nome.
  const aprovadas = useDados<{ prioridades: Prioridades | null }>("/carteira/prioridades");
  const prioridades = aprovadas.estado === "pronto" ? aprovadas.dados.prioridades : null;
  const impactos = new Map(prioridades?.clientes.map((c) => [c.cliente_id, c]));
  const clientes = naOrdem(consulta.estado === "pronto" ? consulta.dados : [], prioridades);
  const primeiro = clientes.find((c) => c.dados_faltando);
  // Se a lista de workflows falhar, a Carteira segue sem esta seção: ela não depende dela.
  const andamentos = useDados<Listagem>("/workflows");
  const aguardando = andamentos.estado === "pronto" ? andamentos.dados.andamentos.filter((a) => a.situacao === "aguardando_aprovacao") : [];
  return (
    <>
      <title>Carteira · Agentico</title>
      <CabecalhoPagina titulo={consulta.estado === "pronto" ? resumoDaCarteira(clientes) : "Carteira"}>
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
            <p className="nota">
              {prioridades ? (
                <>Na ordem do <Link to={`/workflows/${prioridades.andamento_id}`}>diagnóstico aprovado</Link>. O impacto é uma estimativa para seis meses.</>
              ) : (
                <>Em ordem de nome. Para estimar o impacto e saber por quem começar, faça o <Link to="/workflows">diagnóstico da carteira</Link>.</>
              )}
            </p>
            <Tabela
              legenda="Clientes e situação dos dados"
              linhas={clientes}
              chave={(c) => c.id}
              colunas={[
                { cabecalho: "Cliente", celula: (c) => <><Link to={`/clientes/${c.id}`}>{c.nome}</Link> {c.sem_estimativa ? <Selo tom="antigo">Sem estimativa</Selo> : null}</> },
                { cabecalho: "Regime", celula: (c) => nomeDoRegime(c.regime) },
                ...(prioridades
                  ? [{
                      cabecalho: "Impacto estimado",
                      valor: true,
                      celula: (c: Cliente) => {
                        const i = impactos.get(c.id);
                        if (!i) return "Fora do último diagnóstico";
                        const { rotulo } = SITUACOES_DO_CLIENTE[i.situacao];
                        // Espaço fixo depois de R$: o valor não quebra no meio quando a coluna aperta.
                        return i.valor === null ? rotulo : `${rotulo}: ${valorComSinal(i.valor).replace("R$ ", "R$\u00a0")}`;
                      },
                    }]
                  : []),
                { cabecalho: "Próximo passo", celula: (c) => c.proximo_passo },
              ]}
            />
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
                    <ul className="lista-simples" aria-label="Workflows aguardando aprovação">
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
