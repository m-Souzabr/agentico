import { useState, type ChangeEvent, type FormEvent } from "react";
import { Botao } from "@/components/Botao";
import { Carregando, Erro } from "@/components/Estado";
import { CabecalhoPagina, Secao } from "@/components/Pagina";
import { chamar, ErroDaApi } from "@/lib/api";
import { useSessao } from "@/lib/sessao";
import { useDados } from "@/lib/useDados";

type Dados = { nome: string; logo: string | null; crc: string | null; pode_mudar_logo: boolean; pode_mudar_crc: boolean };

function Formulario({ inicial }: { inicial: Dados }) {
  const { expirar } = useSessao();
  const [dados, setDados] = useState(inicial);
  const [erro, setErro] = useState<string | null>(null);
  const [salvo, setSalvo] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  async function gravar(caminho: string, init: RequestInit, aviso: string) {
    setErro(null);
    setSalvo(null);
    setOcupado(true);
    try {
      setDados((await (await chamar(caminho, init)).json()) as Dados);
      setSalvo(aviso);
    } catch (e) {
      if (e instanceof ErroDaApi && e.status === 401) expirar();
      else setErro(e instanceof ErroDaApi ? e.message : "Não foi possível concluir");
    } finally {
      setOcupado(false);
    }
  }

  function salvarCrc(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const crc = String(new FormData(e.currentTarget).get("crc") ?? "");
    void gravar("/escritorio/crc", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ crc }) }, "CRC salvo.");
  }

  function enviarLogo(e: ChangeEvent<HTMLInputElement>) {
    const arquivo = e.target.files?.[0];
    e.target.value = "";
    if (!arquivo) return;
    const corpo = new FormData();
    corpo.append("arquivo", arquivo, arquivo.name);
    void gravar("/escritorio/logo", { method: "POST", body: corpo }, "Logo salva.");
  }

  return (
    <div className="conteudo">
      <p className="nota">A logo e o CRC aparecem em todos os pareceres entregues aos clientes de {dados.nome}.</p>
      <div aria-live="polite" className="mensagens">
        {erro ? <p role="alert" className="campo-erro">{erro}</p> : null}
        {salvo ? <p className="campo-ok">{salvo}</p> : null}
      </div>
      <Secao titulo="Seu CRC">
        {dados.pode_mudar_crc ? (
          <form key={dados.crc} onSubmit={salvarCrc} className="formulario painel" aria-label="Seu CRC">
            <label>
              Número do registro
              <input name="crc" defaultValue={dados.crc ?? ""} maxLength={30} autoComplete="off" placeholder="SP-123456/O-7" aria-describedby="dica-crc" />
              <span id="dica-crc" className="dica">Sai na assinatura dos pareceres que você aprova.</span>
            </label>
            <Botao type="submit" disabled={ocupado}>Salvar CRC</Botao>
          </form>
        ) : (
          <p className="nota">Cada contador responsável informa o próprio CRC, porque é ele quem aprova e assina.</p>
        )}
      </Secao>
      <Secao titulo="Logo do escritório">
        {dados.logo ? <img className="logo-escritorio" src={dados.logo} alt={`Logo de ${dados.nome}`} /> : <p className="nota">Sem logo. O parecer mostra o nome do escritório.</p>}
        {dados.pode_mudar_logo ? (
          <>
            <label className="soltar">
              {dados.logo ? "Trocar a logo" : "Escolher a logo"}
              <span className="dica">PNG ou JPEG, até 500 KB. Em fundo branco ou transparente.</span>
              <input type="file" className="so-leitor" accept="image/png,image/jpeg" disabled={ocupado} onChange={enviarLogo} />
            </label>
            {dados.logo ? <Botao variante="contorno" disabled={ocupado} onClick={() => void gravar("/escritorio/logo", { method: "DELETE" }, "Logo removida.")}>Remover a logo</Botao> : null}
          </>
        ) : null}
      </Secao>
    </div>
  );
}

export function Escritorio() {
  const consulta = useDados<Dados>("/escritorio");
  return (
    <>
      <title>Escritório · Agentico</title>
      <CabecalhoPagina titulo="Escritório" trilha={[{ rotulo: "Escritório" }]} />
      {consulta.estado === "pronto" ? (
        <Formulario inicial={consulta.dados} />
      ) : (
        <div className="conteudo">
          {consulta.estado === "carregando" ? <Carregando texto="Abrindo o cadastro" /> : <Erro titulo="Não foi possível abrir o cadastro" detalhe={consulta.mensagem} />}
        </div>
      )}
    </>
  );
}
