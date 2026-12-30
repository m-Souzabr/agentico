import type { Metadata } from "next";
import Link from "next/link";
import { BotaoLink } from "@/components/Botao";
import { Erro, Vazio } from "@/components/Estado";
import { CabecalhoPagina, Destaque, Secao } from "@/components/Pagina";
import { Tabela } from "@/components/Tabela";
import { chamarJson, ErroDaApi } from "@/lib/api";
import { nomeDoRegime, resumoDaCarteira, type Cliente } from "@/lib/clientes";

export const metadata: Metadata = { title: "Carteira" };

export default async function Carteira() {
  let clientes: Cliente[] = [];
  let falha: string | null = null;
  try {
    clientes = await chamarJson<Cliente[]>("/clientes");
  } catch (e) {
    if (!(e instanceof ErroDaApi)) throw e;
    falha = e.message;
  }
  const primeiro = clientes.find((c) => c.dados_faltando);
  return (
    <>
      <CabecalhoPagina titulo={falha ? "Carteira" : resumoDaCarteira(clientes)}>
        {primeiro ? (
          <Destaque
            chamada="Comece por aqui"
            texto={`${primeiro.proximo_passo} de ${primeiro.nome}`}
            acao={<BotaoLink href={`/clientes/${primeiro.id}`} variante="escuro">Abrir cliente</BotaoLink>}
          />
        ) : null}
      </CabecalhoPagina>
      <div className="conteudo">
        {falha ? (
          <Erro titulo="Não foi possível carregar a carteira" detalhe={falha} />
        ) : clientes.length === 0 ? (
          <Vazio titulo="Nenhum cliente na carteira ainda">
            <p className="nota">Cadastre os clientes para o app mostrar o que a reforma muda para cada um.</p>
            <BotaoLink href="/clientes" variante="contorno">Adicionar clientes</BotaoLink>
          </Vazio>
        ) : (
          <Secao titulo="Clientes">
            <p className="nota">
              O impacto da reforma em reais ainda não é calculado: depende do motor de cálculo e das regras conferidas pelo contador. Por enquanto, a lista mostra o que falta para a análise.
            </p>
            <Tabela
              legenda="Clientes e situação dos dados"
              linhas={clientes}
              chave={(c) => c.id}
              colunas={[
                { cabecalho: "Cliente", celula: (c) => <Link href={`/clientes/${c.id}`}>{c.nome}</Link> },
                { cabecalho: "Regime", celula: (c) => nomeDoRegime(c.regime) },
                { cabecalho: "Próximo passo", celula: (c) => c.proximo_passo },
              ]}
            />
            <div className="grupo">
              <BotaoLink href="/clientes" variante="contorno">Adicionar clientes</BotaoLink>
            </div>
          </Secao>
        )}
      </div>
    </>
  );
}
