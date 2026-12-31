import type { ReactNode } from "react";
import { Botao } from "@/components/Botao";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";

/** Pergunta antes de apagar. O foco começa em "Cancelar" e Esc fecha sem fazer nada. */
export function Confirmar({ children, titulo, descricao, confirmar, ocupado, aoConfirmar }: { children: ReactNode; titulo: string; descricao: string; confirmar: string; ocupado: boolean; aoConfirmar: () => void }) {
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Botao variante="contorno" disabled={ocupado}>{children}</Botao>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{titulo}</AlertDialogTitle>
          <AlertDialogDescription>{descricao}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancelar</AlertDialogCancel>
          <AlertDialogAction onClick={aoConfirmar}>{confirmar}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
