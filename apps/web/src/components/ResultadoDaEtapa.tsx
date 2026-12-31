import { useState } from "react";
import { Acoes } from "@/components/Acoes";
import { NumerosDaAnalise } from "@/components/Analise";
import { Botao } from "@/components/Botao";
import type { Analise } from "@/lib/analise";
import { dataPorExtenso } from "@/lib/pareceres";
import type { Acao } from "@/lib/useAcao";
import type { Andamento } from "@/lib/workflows";

type ItemDaNota = { id: string; nota: string; emissao: string; item: number; codigo: string; descricao: string; cst: string | null; c_class_trib: string | null; ncm: string | null; propria: boolean; problemas: string[] };
type RevisaoDasNotas = { notas: number; itens: number; com_problema: number; erros: ItemDaNota[]; fonte: string };
type Plano = { tarefas: { id: string; titulo: string; prazo: string | null }[]; comunicado: string };
type Props = { a: Andamento; acao: Acao; ocupado: boolean };

const MANTER = "manter";

/** Caixas de seleção que viram premissas: marcado segue o plano, desmarcado guarda "manter". */
function useDecisoes(a: Andamento, prefixo: string, ids: readonly string[]) {
  const [fora, setFora] = useState(() => new Set(ids.filter((id) => a.premissas[`${prefixo}:${id}`] === MANTER)));
  const alternar = (id: string) =>
    setFora((antes) => {
      const novo = new Set(antes);
      if (!novo.delete(id)) novo.add(id);
      return novo;
    });
  const premissas = Object.fromEntries([...fora].map((id) => [`${prefixo}:${id}`, MANTER]));
  return { fora, alternar, premissas };
}

function Salvar({ a, acao, ocupado, premissas }: Props & { premissas: Record<string, string> }) {
  const [salvo, setSalvo] = useState(false);
  if (a.estado === "aprovado") return <p className="nota">Aprovado. Para mudar uma decisão, desfaça a aprovação.</p>;
  return (
    <>
      {salvo ? <p role="status" className="campo-ok">Decisões salvas</p> : null}
      <Acoes>
        <Botao variante="contorno" disabled={ocupado} onClick={async () => setSalvo(await acao(`/workflows/${a.id}/salvar`, { premissas }))}>Salvar decisões</Botao>
      </Acoes>
    </>
  );
}

function Notas({ r, ...p }: Props & { r: RevisaoDasNotas }) {
  const d = useDecisoes(p.a, "item", r.erros.map((e) => e.id));
  if (r.com_problema === 0) return <p>Nenhum problema de classificação em {r.itens} itens de {r.notas} notas.</p>;
  const maisQueALista = r.com_problema - r.erros.length;
  return (
    <>
      <p>
        <strong>{r.com_problema} de {r.itens} itens</strong> têm problema de classificação, em {r.notas} notas. Desmarque o que não precisa de correção.
      </p>
      <ul className="decisoes" aria-label="Itens a corrigir">
        {r.erros.map((e) => (
          <li key={e.id}>
            <label>
              <input type="checkbox" checked={!d.fora.has(e.id)} disabled={p.a.estado === "aprovado"} onChange={() => d.alternar(e.id)} />
              <span>
                Nota {e.nota}, item {e.item}: {e.descricao || e.codigo}
                <span className="dica">
                  {e.problemas.join("; ")} · CST {e.cst ?? "vazio"} · cClassTrib {e.c_class_trib ?? "vazio"} · NCM {e.ncm ?? "vazio"}
                  {e.propria ? "" : " · nota de fornecedor"}
                </span>
              </span>
            </label>
          </li>
        ))}
      </ul>
      {maisQueALista > 0 ? <p className="nota">Há mais {maisQueALista} itens com problema, de menor valor, fora desta lista.</p> : null}
      <p className="nota">A conferência olha a estrutura dos códigos, não se o código é o certo para o produto. Fonte: {r.fonte}.</p>
      <Salvar {...p} premissas={d.premissas} />
    </>
  );
}

function PlanoDeAcao({ r, ...p }: Props & { r: Plano }) {
  const d = useDecisoes(p.a, "tarefa", r.tarefas.map((t) => t.id));
  const [comunicado, setComunicado] = useState(p.a.premissas.comunicado ?? r.comunicado);
  const texto = comunicado.trim();
  return (
    <>
      <p>Na aprovação, as tarefas marcadas são abertas e o comunicado fica registrado no cliente.</p>
      <ul className="decisoes" aria-label="Tarefas do plano">
        {r.tarefas.map((t) => (
          <li key={t.id}>
            <label>
              <input type="checkbox" checked={!d.fora.has(t.id)} disabled={p.a.estado === "aprovado"} onChange={() => d.alternar(t.id)} />
              <span>
                {t.titulo}
                {t.prazo ? <span className="dica">Até {dataPorExtenso(t.prazo)}</span> : null}
              </span>
            </label>
          </li>
        ))}
      </ul>
      <label>
        Comunicado ao cliente
        <textarea rows={12} maxLength={4000} value={comunicado} readOnly={p.a.estado === "aprovado"} onChange={(e) => setComunicado(e.target.value)} />
        <span className="dica">O app não envia: a aprovação abre a tarefa de envio.</span>
      </label>
      <Salvar {...p} premissas={texto && texto !== r.comunicado.trim() ? { ...d.premissas, comunicado: texto } : d.premissas} />
    </>
  );
}

/** O que o agente produziu na etapa de análise, com as decisões que o contador pode tomar. */
export function ResultadoDaEtapa(p: Props) {
  const etapa = p.a.etapas[1];
  if (!etapa || etapa.estado !== "concluida") return null;
  const r = etapa.resultado;
  // Recalcular troca o resultado: as decisões na tela recomeçam do que está salvo.
  const chave = etapa.concluida_em ?? "";
  if ("analise" in r) return <NumerosDaAnalise a={r.analise as Analise} />;
  if ("erros" in r) return <Notas key={chave} {...p} r={r as unknown as RevisaoDasNotas} />;
  if ("comunicado" in r) return <PlanoDeAcao key={chave} {...p} r={r as unknown as Plano} />;
  return null;
}
