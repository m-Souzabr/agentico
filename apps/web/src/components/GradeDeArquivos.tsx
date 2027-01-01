import type { ReactNode } from "react";
import { FileText } from "lucide-react";
import { Tabela, type Coluna } from "@/components/Tabela";

/**
 * A lista de arquivos do app: o nome sempre primeiro, com o mesmo ícone, e depois só as colunas
 * que aquela tela tem (tipo, mês, situação, ações).
 */
export function GradeDeArquivos<T extends { nome: string }>({ legenda, arquivos, chave, colunas, href }: { legenda: string; arquivos: readonly T[]; chave: (a: T) => string; colunas: readonly Coluna<T>[]; href?: (a: T) => string }) {
  const nome = (a: T): ReactNode => (
    <span className="arquivo-nome">
      <FileText aria-hidden="true" />
      {href ? <a href={href(a)}>{a.nome}</a> : a.nome}
    </span>
  );
  return <Tabela legenda={legenda} linhas={arquivos} chave={chave} colunas={[{ cabecalho: "Arquivo", celula: nome }, ...colunas]} />;
}
