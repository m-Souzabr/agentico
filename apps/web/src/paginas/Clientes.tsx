import { Acoes } from "@/components/Acoes";
import { Abas } from "@/components/Abas";
import { useState, type ChangeEvent, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { Botao, BotaoLink } from "@/components/Botao";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { Selo } from "@/components/Selo";
import { Tabela } from "@/components/Tabela";
import { enviarJson, ErroDaApi } from "@/lib/api";
import { cursorNaMascara, erroDoCnpj, formatarCnpj, mascararCnpj } from "@/lib/cnpj";
import { contarFaltando, nomeDoRegime, REGIMES, situacao, type Cliente } from "@/lib/clientes";
import { useDados } from "@/lib/useDados";
import { useSessao } from "@/lib/sessao";

/** Confere o formulário antes de enviar; o servidor confere de novo. Devolve a mensagem ou null. */
export function erroDoCadastro(nome: string, cnpj: string, regime: string): string | null {
  if (!nome.trim()) return "Informe o nome do cliente";
  const erro = erroDoCnpj(cnpj);
  if (erro) return erro;
  if (regime && !(regime in REGIMES)) return "Escolha um regime da lista";
  return null;
}

/** Formata o CNPJ no próprio campo, sem jogar o cursor para o fim quando se corrige o meio. */
function aplicarMascara(e: ChangeEvent<HTMLInputElement>) {
  const campo = e.target;
  const antes = campo.value.slice(0, campo.selectionStart ?? campo.value.length).replace(/[^0-9A-Za-z]/g, "").length;
  campo.value = mascararCnpj(campo.value);
  const cursor = cursorNaMascara(campo.value, antes);
  campo.setSelectionRange(cursor, cursor);
}

function FormularioCliente() {
  const navegar = useNavigate();
  const { expirar } = useSessao();
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  async function enviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const dados = new FormData(e.currentTarget);
    const nome = String(dados.get("nome") ?? "").trim();
    const cnpj = String(dados.get("cnpj") ?? "");
    const regime = String(dados.get("regime") ?? "");
    const problema = erroDoCadastro(nome, cnpj, regime);
    if (problema) return setErro(problema);
    setErro(null);
    setEnviando(true);
    try {
      const criado = (await (await enviarJson("/clientes", { nome, cnpj, regime: regime || null })).json()) as { id: string };
      navegar(`/clientes/${criado.id}`);
    } catch (e) {
      if (e instanceof ErroDaApi && e.status === 401) return expirar();
      setErro(e instanceof ErroDaApi ? e.message : "Não foi possível cadastrar");
      setEnviando(false);
    }
  }
  return (
    <form onSubmit={enviar} className="formulario painel" aria-label="Cadastrar cliente" noValidate>
      <label>
        Nome do cliente
        <input name="nome" required maxLength={200} />
      </label>
      <label>
        CNPJ
        <input name="cnpj" required inputMode="text" autoCapitalize="characters" autoComplete="off" onChange={aplicarMascara} placeholder="00.000.000/0000-00" aria-describedby="dica-cnpj" />
        <span id="dica-cnpj" className="dica">
          Aceita números e letras, como nos novos CNPJ
        </span>
      </label>
      <label>
        Regime
        <select name="regime" defaultValue="">
          <option value="">Ainda não sei</option>
          {Object.entries(REGIMES).map(([valor, nome]) => (
            <option key={valor} value={valor}>
              {nome}
            </option>
          ))}
        </select>
      </label>
      {erro ? (
        <p role="alert" className="campo-erro">
          {erro}
        </p>
      ) : null}
      <Acoes>
        <Botao type="submit" disabled={enviando}>
          {enviando ? "Salvando…" : "Cadastrar cliente"}
        </Botao>
      </Acoes>
    </form>
  );
}

export function Clientes() {
  const [parametros, setParametros] = useSearchParams();
  const busca = (parametros.get("busca") ?? "").trim().slice(0, 100);
  const consulta = useDados<Cliente[]>(`/clientes${busca ? `?busca=${encodeURIComponent(busca)}` : ""}`);
  const clientes = consulta.estado === "pronto" ? consulta.dados : [];
  const faltando = contarFaltando(clientes);
  function buscar(dados: FormData) {
    const termo = String(dados.get("busca") ?? "").trim();
    setParametros(termo ? { busca: termo } : {});
  }
  return (
    <>
      <title>Clientes · Agentico</title>
      <CabecalhoPagina trilha={[{ rotulo: "Clientes" }]} titulo={faltando > 0 ? `${faltando} ${faltando === 1 ? "cliente tem" : "clientes têm"} dados faltando` : "Clientes"} />
      <div className="conteudo">
        <Abas
          rotulo="Clientes"
          abas={[
            {
              id: "lista",
              rotulo: "Meus clientes",
              conteudo: (
                <>
        <form key={busca} role="search" className="busca" action={buscar}>
          <label>
            <span className="so-leitor">Buscar cliente por nome ou CNPJ</span>
            <input name="busca" type="search" defaultValue={busca} placeholder="Buscar por nome ou CNPJ" />
          </label>
          <Botao variante="contorno" type="submit">
            Buscar
          </Botao>
        </form>
        {consulta.estado === "carregando" ? (
          <Carregando texto="Carregando os clientes" />
        ) : consulta.estado === "erro" ? (
          <Erro titulo="Não foi possível carregar os clientes" detalhe={consulta.mensagem} />
        ) : clientes.length === 0 ? (
          <Vazio titulo={busca ? "Nenhum cliente encontrado" : "Nenhum cliente cadastrado"}>
            <p className="nota">{busca ? "Tente outro nome ou CNPJ." : "Cadastre o primeiro cliente na aba Adicionar."}</p>
          </Vazio>
        ) : (
          <Tabela
            legenda="Clientes do escritório"
            linhas={clientes}
            chave={(c) => c.id}
            colunas={[
              { cabecalho: "Cliente", celula: (c) => <><Link to={`/clientes/${c.id}`}>{c.nome}</Link> {c.sem_estimativa ? <Selo tom="antigo">Sem estimativa</Selo> : null}</> },
              { cabecalho: "CNPJ", celula: (c) => (c.cnpj ? formatarCnpj(c.cnpj) : "—") },
              { cabecalho: "Regime", celula: (c) => nomeDoRegime(c.regime) },
              { cabecalho: "Balancete", celula: (c) => situacao(c.tem_balancete) },
              { cabecalho: "XML", celula: (c) => situacao(c.tem_xml) },
              { cabecalho: "Próximo passo", celula: (c) => c.proximo_passo },
            ]}
          />
        )}
                </>
              ),
            },
            {
              id: "adicionar",
              rotulo: "Adicionar",
              conteudo: (
                <>
        <Secao titulo="Importar do Domínio">
          <p className="nota">Traga a relação de empresas e os balancetes de uma vez. O app confere e você escolhe quem entra.</p>
          <div>
            <BotaoLink href="/clientes/importar">Importar do Domínio</BotaoLink>
          </div>
        </Secao>
        <Secao titulo="Cadastrar cliente">
          <FormularioCliente />
        </Secao>
                </>
              ),
            },
          ]}
        />
      </div>
    </>
  );
}
