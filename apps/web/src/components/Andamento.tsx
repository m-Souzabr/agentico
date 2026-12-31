import { Acoes } from "@/components/Acoes";
import { Botao } from "@/components/Botao";
import { useState } from "react";
import { useNavigate } from "react-router";
import { Secao } from "@/components/Pagina";
import { nomeDoPeriodo, TIPOS } from "@/lib/clientes";
import type { Acao } from "@/lib/useAcao";
import type { Andamento } from "@/lib/workflows";

export function DeOndeVeio({ a }: { a: Andamento }) {
  return (
    <Secao titulo="De onde veio">
      <p className="nota">Os arquivos e as regras da tabela fiscal (com a versão) que cada etapa usou.</p>
      {a.etapas
        .filter((e) => e.quem === "agente")
        .map((e) => (
          <div key={e.numero} className="origem">
            <h3>
              Etapa {e.numero}: {e.titulo}
            </h3>
            {e.estado !== "concluida" && e.arquivos.length === 0 && e.regras.length === 0 ? (
              <p className="nota">Esta etapa ainda não rodou.</p>
            ) : e.arquivos.length === 0 && e.regras.length === 0 ? (
              <p className="nota">Nenhum arquivo nem regra fiscal usados nesta etapa.</p>
            ) : (
              <>
                {e.arquivos.length > 0 ? (
                  <ul className="lista-simples" aria-label={`Arquivos usados na etapa ${e.numero}`}>
                    {e.arquivos.map((f, i) => (
                      <li key={f.id ?? i}>
                        {f.nome}
                        {f.tipo ? ` · ${TIPOS[f.tipo] ?? f.tipo}` : ""}
                        {f.competencia ? ` · ${nomeDoPeriodo(f.competencia)}` : ""}
                      </li>
                    ))}
                  </ul>
                ) : null}
                {e.regras.length > 0 ? (
                  <ul className="lista-simples" aria-label={`Regras fiscais usadas na etapa ${e.numero}`}>
                    {e.regras.map((r) => (
                      <li key={`${r.tributo}-${r.chave}`}>
                        {r.tributo} · {r.chave} · versão <code>{r.versao}</code>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="nota">Nenhuma regra fiscal usada nesta etapa.</p>
                )}
              </>
            )}
          </div>
        ))}
    </Secao>
  );
}

/** Anotações do andamento, com "Salvar e sair". */
export function Anotacoes({ a, acao, ocupado }: { a: Andamento; acao: Acao; ocupado: boolean }) {
  const navegar = useNavigate();
  const [anotacoes, setAnotacoes] = useState(a.anotacoes);
  const [salvo, setSalvo] = useState(false);
  async function salvar(sair: boolean) {
    setSalvo(false);
    if (await acao(`/workflows/${a.id}/salvar`, { anotacoes })) {
      if (sair) navegar("/workflows");
      else setSalvo(true);
    }
  }
  return (
    <Secao titulo="Anotações">
      <form
        className="formulario painel"
        aria-label="Anotações do andamento"
        onSubmit={(ev) => {
          ev.preventDefault();
          void salvar(false);
        }}
      >
        <label>
          Para você ou para quem continuar
          <textarea value={anotacoes} onChange={(ev) => setAnotacoes(ev.target.value)} rows={4} maxLength={5000} />
        </label>
        {salvo ? (
          <p role="status" className="campo-ok">
            Salvo
          </p>
        ) : null}
        <Acoes>
          <Botao variante="contorno" type="submit" disabled={ocupado}>
            Salvar
          </Botao>
          <Botao disabled={ocupado} onClick={() => void salvar(true)}>
            Salvar e sair
          </Botao>
        </Acoes>
      </form>
    </Secao>
  );
}
