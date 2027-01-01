import { BarraDivergente } from "@/components/BarraDivergente";
import { Selo } from "@/components/Selo";
import { CONFIANCA, MOTIVOS, reais, textoDoValor, type Analise, type Motivo } from "@/lib/analise";
import { nomeDoPeriodo } from "@/lib/clientes";

export function Motivos({ motivos }: { motivos: readonly Motivo[] }) {
  if (motivos.length === 0) return <span className="nota">Nada a fazer agora</span>;
  return (
    <ul className="motivos">
      {motivos.map((m) => (
        <li key={m.texto}>
          <Selo tom={MOTIVOS[m.tipo].tom}>{MOTIVOS[m.tipo].rotulo}</Selo> {m.texto}
        </li>
      ))}
    </ul>
  );
}

export function Efeito({ a, maximo }: { a: Analise; maximo: number }) {
  const texto = textoDoValor(a);
  if (a.valor === null || Number(a.valor) === 0) return <span className="nota">{texto}</span>;
  return (
    <>
      <strong>{texto}</strong>
      <BarraDivergente valor={Number(a.valor)} maximo={maximo} descricao={`${texto} no semestre`} />
    </>
  );
}

/** Os números de um cliente: resultado, projeção, ressalvas e a conta aberta. */
export function NumerosDaAnalise({ a }: { a: Analise }) {
  if (a.situacao === "sem_estimativa" || !a.projecao) return <p className="aviso-fonte">Ainda não dá para estimar. {a.motivo}.</p>;
  const p = a.projecao;
  return (
    <>
      <p>
        <strong>{a.motivo}.</strong> Semestre a partir de {nomeDoPeriodo(a.periodo)}. {a.confianca ? `${CONFIANCA[a.confianca]}.` : ""}
      </p>
      <dl className="linhas">
        {a.resultado.map((r) => (
          <div key={r.rotulo}><dt>{r.rotulo}</dt><dd>{reais(r.valor)}</dd></div>
        ))}
        {a.situacao !== "sem_mudanca" ? (
          <>
            <div><dt>Efeito por mês</dt><dd>{reais(p.mensal)}</dd></div>
            <div><dt>Efeito em 12 meses</dt><dd>{reais(p.anual)}</dd></div>
          </>
        ) : null}
      </dl>
      <ul className="lista-simples nota">
        {a.ressalvas.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
      <details>
        <summary>Ver a conta</summary>
        <ul className="lista-simples nota">
          {a.memoria.map((m, i) => (
            <li key={i}>
              {m.descricao}: {m.formula} = {m.valor}
            </li>
          ))}
        </ul>
      </details>
    </>
  );
}
