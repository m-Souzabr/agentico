import { Acoes } from "@/components/Acoes";
import { Button } from "@/components/ui/button";
import { Abas } from "@/components/Abas";
import { Passos } from "@/components/Passos";
import { useState, type ChangeEvent } from "react";
import { BotaoLink } from "@/components/Botao";
import { Vazio } from "@/components/Estado";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { Tabela } from "@/components/Tabela";
import { chamar, ErroDaApi } from "@/lib/api";
import { useSessao } from "@/lib/sessao";

type Regra = { tributo: string; chave: string; vigencia_inicio: string };
type Resultado = { cadastradas: Regra[]; ja_existiam: Regra[]; diferentes: Regra[] };

const COLUNAS = "tributo;chave;valor;unidade;vigencia_inicio;vigencia_fim;norma;descricao";
/** Só o cabeçalho: nenhum valor fiscal mora no código. O BOM faz o Excel abrir como UTF-8. */
const MODELO = `data:text/csv;charset=utf-8,${encodeURIComponent(`\ufeff${COLUNAS}\r\n`)}`;
const GRUPOS: [keyof Resultado, string, string][] = [
  ["diferentes", "Já existem com outro conteúdo: nada mudou nelas", "Diferentes"],
  ["cadastradas", "Cadastradas agora, falta revisar", "Cadastradas"],
  ["ja_existiam", "Já existiam iguais", "Já existiam"],
];

const dataBr = (iso: string) => iso.split("-").reverse().join("/");

function Grupo({ titulo, regras }: { titulo: string; regras: Regra[] }) {
  return (
    <Secao titulo={`${titulo} (${regras.length})`}>
      <Tabela
        legenda={titulo}
        linhas={regras}
        chave={(r) => `${r.tributo}-${r.chave}-${r.vigencia_inicio}`}
        colunas={[
          { cabecalho: "Tributo", celula: (r) => r.tributo },
          { cabecalho: "Chave", celula: (r) => r.chave },
          { cabecalho: "Vigência a partir de", celula: (r) => dataBr(r.vigencia_inicio) },
        ]}
      />
    </Secao>
  );
}

function Envio() {
  const { expirar } = useSessao();
  const [resultado, setResultado] = useState<Resultado | null>(null);
  const [erros, setErros] = useState<string[]>([]);
  const [ocupado, setOcupado] = useState(false);

  async function enviar(e: ChangeEvent<HTMLInputElement>) {
    const arquivo = e.target.files?.[0];
    e.target.value = ""; // permite escolher o mesmo arquivo de novo, depois de corrigido
    if (!arquivo) return;
    setResultado(null);
    setErros([]);
    setOcupado(true);
    const corpo = new FormData();
    corpo.append("arquivo", arquivo, arquivo.name);
    try {
      setResultado((await (await chamar("/regras/importacao", { method: "POST", body: corpo })).json()) as Resultado);
    } catch (falha) {
      if (falha instanceof ErroDaApi && falha.status === 401) expirar();
      else setErros(falha instanceof ErroDaApi ? falha.message.split("\n") : ["Não foi possível concluir"]);
    } finally {
      setOcupado(false);
    }
  }

  return (
    <div className="conteudo">
      <Passos atual={resultado ? 2 : 0} passos={[{ nome: "Preparar a planilha", feito: resultado !== null }, { nome: "Enviar", feito: resultado !== null }, { nome: "Revisar no painel" }]} />
      <Secao titulo="Envie a planilha de regras">
        <p className="nota">
          CSV em UTF-8, separado por ponto e vírgula, com vírgula no decimal e datas em dia/mês/ano. A unidade é
          percentual, reais ou fator, e só o fim da vigência pode ficar vazio. A primeira linha é:
        </p>
        <p className="nota">
          <code>{COLUNAS.replaceAll(";", ";\u200b")}</code>
        </p>
        <p className="nota">
          <a href={MODELO} download="regras.csv">Baixar planilha modelo</a>
        </p>
        <label className="soltar">
          {ocupado ? "Lendo…" : "Escolher a planilha"}
          <span className="dica">Um erro em qualquer linha impede o cadastro de todas.</span>
          <input type="file" className="so-leitor" accept=".csv" disabled={ocupado} onChange={(e) => void enviar(e)} />
        </label>
      </Secao>
      <div aria-live="polite" className="mensagens">
        {erros.length > 0 ? (
          <div role="alert" className="campo-erro">
            <p>
              <strong>Nada foi cadastrado.</strong>
            </p>
            <ul className="lista-simples">
              {erros.map((erro) => (
                <li key={erro}>{erro}</li>
              ))}
            </ul>
          </div>
        ) : null}
        {resultado ? (
          <>
            <p className="aviso-fonte">
              {resultado.cadastradas.length} cadastrada(s), {resultado.ja_existiam.length} já existia(m),{" "}
              {resultado.diferentes.length} diferente(s). O app só usa uma regra depois que o contador responsável a revisa.
            </p>
            <Acoes>
              <Button asChild><a href="/admin/painel/regra/">Revisar no painel</a></Button>
            </Acoes>
          </>
        ) : null}
      </div>
      {resultado && GRUPOS.some(([g]) => resultado[g].length) ? (
        <Abas
          rotulo="Resultado da importação"
          parametro="grupo"
          abas={GRUPOS.filter(([g]) => resultado[g].length).map(([g, titulo, curto]) => ({ id: g, rotulo: curto, contador: resultado[g].length, conteudo: <Grupo titulo={titulo} regras={resultado[g]} /> }))}
        />
      ) : null}
    </div>
  );
}

export function ImportarRegras() {
  const { usuario } = useSessao();
  return (
    <>
      <title>Importar regras · Agentico</title>
      <CabecalhoPagina titulo="Importar regras fiscais" trilha={[{ rotulo: "Importar regras" }]} />
      {usuario?.papel === "usuario" ? (
        <div className="conteudo">
          <Vazio titulo="Só o administrador e o contador responsável cadastram regras">
            <BotaoLink href="/" variante="contorno">Ir para a Carteira</BotaoLink>
          </Vazio>
        </div>
      ) : (
        <Envio />
      )}
    </>
  );
}
