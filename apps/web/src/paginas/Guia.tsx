import { useState } from "react";
import { BarraDivergente } from "@/components/BarraDivergente";
import { Botao } from "@/components/Botao";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { Filtro } from "@/components/Filtro";
import { CabecalhoPagina, Destaque, Secao } from "@/components/Pagina";
import { Tabela } from "@/components/Tabela";
import { formatarVariacao } from "@/design/moeda";
import { receberTexto } from "@/lib/fluxo";

const exemplo = [
  { id: "a", nome: "Cliente de exemplo A", regime: "Simples", valor: 14200 },
  { id: "b", nome: "Cliente de exemplo B", regime: "Lucro Real", valor: -17250 },
  { id: "c", nome: "Cliente de exemplo C", regime: "Simples", valor: 0 },
];

function RespostaAosPoucos() {
  const [texto, setTexto] = useState("");
  const [estado, setEstado] = useState<"parado" | "recebendo" | "erro">("parado");
  async function testar() {
    setTexto("");
    setEstado("recebendo");
    try {
      await receberTexto("/resposta-de-teste", (t) => setTexto((antes) => antes + t));
      setEstado("parado");
    } catch {
      setEstado("erro");
    }
  }
  return (
    <Secao titulo="Resposta aos poucos">
      <p className="nota">O caminho que o chat vai usar: o servidor manda o texto em pedaços e a tela mostra cada um ao chegar.</p>
      <div className="grupo">
        <Botao variante="contorno" disabled={estado === "recebendo"} onClick={testar}>Testar resposta</Botao>
      </div>
      <p aria-live="polite" aria-busy={estado === "recebendo"}>{texto}</p>
      {estado === "erro" ? <Erro titulo="A resposta foi interrompida" detalhe="Tente de novo." /> : null}
    </Secao>
  );
}

/** Guia vivo dos componentes: dados fictícios, só para ver o visual e os estados. */
export function Guia() {
  const [filtro, setFiltro] = useState("Todos");
  return (
    <>
      <title>Guia visual · Agentico</title>
      <CabecalhoPagina titulo="Guia visual" data="Dados fictícios">
        <Destaque chamada="Faixa de destaque" texto="Aparece uma vez por página, com a ação mais importante" acao={<Botao variante="escuro">Ação</Botao>} />
      </CabecalhoPagina>
      <div className="conteudo">
        <Secao titulo="Botões e filtros">
          <div className="grupo">
            <Botao>Principal</Botao>
            <Botao variante="contorno">Contorno</Botao>
            <Botao variante="escuro">Escuro</Botao>
            <Botao disabled>Desativado</Botao>
          </div>
          <div className="grupo">
            {["Todos", "Pagam mais", "Ganham"].map((n) => (
              <Filtro key={n} rotulo={n} ativo={filtro === n} aoEscolher={() => setFiltro(n)} />
            ))}
          </div>
        </Secao>
        <Secao titulo="Tabela com barra de impacto">
          <Tabela
            legenda="Impacto por cliente, em reais por semestre"
            linhas={exemplo}
            chave={(l) => l.id}
            colunas={[
              { cabecalho: "Cliente", celula: (l) => l.nome },
              { cabecalho: "Regime", celula: (l) => l.regime },
              { cabecalho: "Impacto", celula: (l) => <BarraDivergente valor={l.valor} maximo={20000} descricao={`${l.nome}: ${formatarVariacao(l.valor)}`} /> },
              { cabecalho: "Valor", numerica: true, celula: (l) => formatarVariacao(l.valor) },
            ]}
          />
        </Secao>
        <Secao titulo="Estados">
          <Carregando texto="Lendo os arquivos do cliente" />
          <Vazio titulo="Nenhum cliente na carteira">
            <p className="nota">Importe os clientes do Domínio ou cadastre um por um.</p>
            <Botao variante="contorno">Adicionar clientes</Botao>
          </Vazio>
          <Erro titulo="Não foi possível ler o arquivo" detalhe="O arquivo está protegido por senha ou em formato não aceito.">
            <Botao variante="contorno">Tentar outro arquivo</Botao>
          </Erro>
        </Secao>
        <RespostaAosPoucos />
      </div>
    </>
  );
}
