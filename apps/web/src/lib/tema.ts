import { useState } from "react";

export type Tema = "claro" | "escuro";

const CHAVE = "agentico-tema";

/** A escolha guardada vale; sem ela, segue o sistema. */
export function temaAtual(): Tema {
  const guardado = globalThis.localStorage?.getItem(CHAVE);
  if (guardado === "claro" || guardado === "escuro") return guardado;
  return globalThis.matchMedia?.("(prefers-color-scheme: dark)").matches ? "escuro" : "claro";
}

export function aplicarTema(tema: Tema = temaAtual()): void {
  document.documentElement.classList.toggle("dark", tema === "escuro");
}

/** Enquanto a pessoa não escolher, acompanha a troca de tema do sistema. */
export function acompanharSistema(): void {
  globalThis.matchMedia?.("(prefers-color-scheme: dark)").addEventListener("change", () => aplicarTema());
}

export function useTema(): [Tema, () => void] {
  const [tema, setTema] = useState(temaAtual);
  function alternar() {
    const novo = tema === "escuro" ? "claro" : "escuro";
    localStorage.setItem(CHAVE, novo);
    aplicarTema(novo);
    setTema(novo);
  }
  return [tema, alternar];
}
