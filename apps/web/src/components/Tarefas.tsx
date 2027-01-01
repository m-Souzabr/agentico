import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { Acoes } from "@/components/Acoes";
import { Botao } from "@/components/Botao";
import { Selo } from "@/components/Selo";
import { Tabela } from "@/components/Tabela";
import { dataPorExtenso } from "@/lib/pareceres";
import { TIPOS_DE_TAREFA, type Tarefa } from "@/lib/tarefas";
import type { Acao } from "@/lib/useAcao";

function Prazo({ t, acao, ocupado }: { t: Tarefa; acao: Acao; ocupado: boolean }) {
  const [editando, setEditando] = useState(false);
  if (t.estado !== "aberta") return <>{t.estado === "concluida" ? "Concluída" : "Dispensada"}{t.encerrada_por ? ` por ${t.encerrada_por}` : ""}</>;
  if (!editando) {
    return (
      <span className="grupo">
        {t.atrasada ? <Selo tom="vencido">Atrasada</Selo> : null}
        <button type="button" className="link" onClick={() => setEditando(true)}>
          {t.prazo ? dataPorExtenso(t.prazo) : "Definir prazo"}
          <span className="so-leitor">{t.prazo ? ": mudar o prazo" : ""} de {t.titulo}</span>
        </button>
      </span>
    );
  }
  return (
    <input
      type="date"
      autoFocus
      aria-label={`Prazo de ${t.titulo}`}
      defaultValue={t.prazo ?? ""}
      disabled={ocupado}
      onBlur={async (e) => {
        const prazo = e.target.value || null;
        if (prazo === t.prazo || (await acao(`/tarefas/${t.id}`, { prazo }))) setEditando(false);
      }}
    />
  );
}

export function TabelaDeTarefas({ tarefas, acao, ocupado, comCliente = true }: { tarefas: readonly Tarefa[]; acao: Acao; ocupado: boolean; comCliente?: boolean }) {
  const mudar = (t: Tarefa, estado: Tarefa["estado"]) => void acao(`/tarefas/${t.id}`, { estado });
  return (
    <Tabela
      legenda="Tarefas"
      linhas={tarefas}
      chave={(t) => t.id}
      destaque={(t) => t.atrasada}
      colunas={[
        {
          cabecalho: "Tarefa",
          celula: (t) => (
            <div className="tarefa">
              {t.titulo}
              {t.detalhe ? (
                <details>
                  <summary>Detalhes{" "}<span className="so-leitor">de {t.titulo}</span></summary>
                  <p className="nota texto-livre">{t.detalhe}</p>
                </details>
              ) : null}
            </div>
          ),
        },
        ...(comCliente ? [{ cabecalho: "Cliente", celula: (t: Tarefa) => (t.cliente_id ? <Link to={`/clientes/${t.cliente_id}?aba=tarefas`}>{t.cliente_nome}</Link> : "Escritório") }] : []),
        { cabecalho: "Tipo", celula: (t) => TIPOS_DE_TAREFA[t.tipo] },
        { cabecalho: "Prazo", celula: (t) => <Prazo t={t} acao={acao} ocupado={ocupado} /> },
        {
          cabecalho: "Ações",
          celula: (t) => (
            <span className="grupo">
              {t.estado === "aberta" ? (
                <>
                  <Botao variante="contorno" disabled={ocupado} onClick={() => mudar(t, "concluida")}>Concluir{" "}<span className="so-leitor">{t.titulo}</span></Botao>
                  <Botao variante="contorno" disabled={ocupado} onClick={() => mudar(t, "dispensada")}>Dispensar{" "}<span className="so-leitor">{t.titulo}</span></Botao>
                </>
              ) : (
                <Botao variante="contorno" disabled={ocupado} onClick={() => mudar(t, "aberta")}>Reabrir{" "}<span className="so-leitor">{t.titulo}</span></Botao>
              )}
            </span>
          ),
        },
      ]}
    />
  );
}

export function NovaTarefa({ acao, ocupado, clienteId, clientes }: { acao: Acao; ocupado: boolean; clienteId?: string; clientes?: readonly { id: string; nome: string }[] }) {
  async function enviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const formulario = e.currentTarget;
    const dados = new FormData(formulario);
    const corpo = {
      titulo: String(dados.get("titulo") ?? "").trim(),
      detalhe: String(dados.get("detalhe") ?? "").trim(),
      prazo: String(dados.get("prazo") ?? "") || null,
      cliente_id: clienteId ?? (String(dados.get("cliente") ?? "") || null),
    };
    if (await acao("/tarefas", corpo)) formulario.reset();
  }
  return (
    <form className="formulario" aria-label="Nova tarefa" onSubmit={enviar}>
      <label>
        O que fazer
        <input name="titulo" required maxLength={300} />
      </label>
      {clientes ? (
        <label>
          Cliente (opcional)
          <select name="cliente" defaultValue="">
            <option value="">Tarefa do escritório</option>
            {clientes.map((c) => (
              <option key={c.id} value={c.id}>{c.nome}</option>
            ))}
          </select>
        </label>
      ) : null}
      <label>
        Prazo (opcional)
        <input name="prazo" type="date" />
      </label>
      <label>
        Detalhes (opcional)
        <textarea name="detalhe" rows={3} maxLength={4000} />
      </label>
      <Acoes>
        <Botao type="submit" disabled={ocupado}>Criar tarefa</Botao>
      </Acoes>
    </form>
  );
}
