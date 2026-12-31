import { useState } from "react";
import { useSearchParams } from "react-router";
import { Abas } from "@/components/Abas";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { Filtro } from "@/components/Filtro";
import { CabecalhoPagina } from "@/components/Pagina";
import { NovaTarefa, TabelaDeTarefas } from "@/components/Tarefas";
import type { Cliente } from "@/lib/clientes";
import { filtroDeTarefa, FILTROS_DE_TAREFA, tarefaCombina, type Tarefa } from "@/lib/tarefas";
import { useAcao } from "@/lib/useAcao";
import { useDados } from "@/lib/useDados";

export function Tarefas() {
  const [parametros, setParametros] = useSearchParams();
  const filtro = filtroDeTarefa(parametros.get("filtro"));
  const [versao, setVersao] = useState(0);
  const consulta = useDados<Tarefa[]>("/tarefas", versao);
  const clientes = useDados<Cliente[]>("/clientes");
  const { executar, erro, ocupado } = useAcao(() => setVersao((v) => v + 1));
  const todas = consulta.estado === "pronto" ? consulta.dados : [];
  const abertas = todas.filter((t) => t.estado === "aberta");
  const atrasadas = abertas.filter((t) => t.atrasada).length;
  const visiveis = todas.filter((t) => tarefaCombina(t, filtro));
  const titulo =
    consulta.estado !== "pronto" ? "Tarefas"
    : atrasadas > 0 ? `${atrasadas} ${atrasadas === 1 ? "tarefa atrasada" : "tarefas atrasadas"}`
    : abertas.length > 0 ? `${abertas.length} ${abertas.length === 1 ? "tarefa aberta" : "tarefas abertas"}`
    : "Nenhuma tarefa aberta";
  return (
    <>
      <title>Tarefas · Agentico</title>
      <CabecalhoPagina trilha={[{ rotulo: "Tarefas" }]} titulo={titulo} />
      <div className="conteudo">
        {erro ? <p role="alert" className="campo-erro">{erro}</p> : null}
        <Abas
          rotulo="Tarefas"
          abas={[
            {
              id: "lista",
              rotulo: "Lista",
              conteudo: (
                <>
                  <div className="grupo" role="group" aria-label="Filtrar tarefas">
                    {FILTROS_DE_TAREFA.map((f) => (
                      <Filtro key={f.id} rotulo={f.rotulo} ativo={filtro === f.id} aoEscolher={() => setParametros(f.id === "abertas" ? {} : { filtro: f.id })} />
                    ))}
                  </div>
                  {consulta.estado === "carregando" ? (
                    <Carregando texto="Conferindo o que falta em cada cliente" />
                  ) : consulta.estado === "erro" ? (
                    <Erro titulo="Não foi possível carregar as tarefas" detalhe={consulta.mensagem} />
                  ) : visiveis.length === 0 ? (
                    <Vazio titulo={filtro === "abertas" ? "Nenhuma tarefa aberta" : "Nenhuma tarefa neste filtro"} />
                  ) : (
                    <TabelaDeTarefas tarefas={visiveis} acao={executar} ocupado={ocupado} />
                  )}
                  <p className="nota">O app abre sozinho o que falta de documento, as inconsistências e o que sai na Receita Federal, e fecha quando a pendência some.</p>
                </>
              ),
            },
            { id: "nova", rotulo: "Nova tarefa", conteudo: <NovaTarefa acao={executar} ocupado={ocupado} clientes={clientes.estado === "pronto" ? clientes.dados : []} /> },
          ]}
        />
      </div>
    </>
  );
}
