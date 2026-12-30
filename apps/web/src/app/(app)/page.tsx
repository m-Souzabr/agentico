import type { Metadata } from "next";
import { BotaoLink } from "@/components/Botao";
import { CabecalhoPagina } from "@/components/Pagina";
import { Vazio } from "@/components/Estado";

export const metadata: Metadata = { title: "Carteira" };

export default function Pagina() {
  return (
    <>
      <CabecalhoPagina titulo="Carteira" />
      <div className="conteudo">
        <Vazio titulo="Nenhum cliente na carteira ainda">
          <p className="nota">Importe os clientes do Domínio ou cadastre um por um. A lista por impacto da reforma aparece aqui.</p>
          <BotaoLink href="/clientes">Adicionar clientes</BotaoLink>
        </Vazio>
      </div>
    </>
  );
}
