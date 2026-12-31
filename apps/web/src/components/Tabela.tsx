import type { ReactNode } from "react";
import { tableFeatures, useTable, type ColumnDef } from "@tanstack/react-table";
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/** `valor`: algarismos de largura fixa. `numerica`: o mesmo, alinhado à direita e sem quebra. */
export type Coluna<T> = { cabecalho: string; celula: (linha: T) => ReactNode; numerica?: boolean; valor?: boolean };

const recursos = tableFeatures({});

const classeDa = <T,>(c: Coluna<T> | undefined) => (c?.numerica ? "text-right whitespace-nowrap tabular-nums" : c?.valor ? "tabular-nums" : undefined);

/** Tabela acessível: cabeçalhos de coluna, legenda e uma coluna de títulos de linha. */
export function Tabela<T extends object>({ legenda, colunas, linhas, chave, destaque }: { destaque?: (l: T) => boolean; legenda: string; colunas: readonly Coluna<T>[]; linhas: readonly T[]; chave: (l: T) => string }) {
  const columns: ColumnDef<typeof recursos, T>[] = colunas.map((c) => ({ id: c.cabecalho, header: c.cabecalho, cell: ({ row }) => c.celula(row.original) }));
  const tabela = useTable({ features: recursos, columns, data: linhas as T[], getRowId: chave });
  const porId = new Map(colunas.map((c) => [c.cabecalho, c]));
  return (
    <Table rotulo={legenda}>
      <TableCaption className="so-leitor">{legenda}</TableCaption>
      <TableHeader>
        {tabela.getHeaderGroups().map((g) => (
          <TableRow key={g.id} className="border-b-2 border-input hover:bg-transparent">
            {g.headers.map((h) => (
              <TableHead key={h.id} scope="col" className={`text-[13px] font-semibold text-muted-foreground ${classeDa(porId.get(h.column.id)) ?? ""}`}>
                <tabela.FlexRender header={h} />
              </TableHead>
            ))}
          </TableRow>
        ))}
      </TableHeader>
      <TableBody>
        {tabela.getRowModel().rows.map((l) => (
          <TableRow key={l.id} className={destaque?.(l.original) ? "destaque-linha" : undefined}>
            {l.getAllCells().map((celula, i) =>
              i === 0 ? (
                <TableHead key={celula.id} scope="row">
                  <tabela.FlexRender cell={celula} />
                </TableHead>
              ) : (
                <TableCell key={celula.id} className={classeDa(porId.get(celula.column.id))}>
                  <tabela.FlexRender cell={celula} />
                </TableCell>
              ),
            )}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
