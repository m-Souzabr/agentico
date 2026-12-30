"use client";

import { useActionState } from "react";
import { entrar, type EstadoLogin } from "./actions";

export default function Login() {
  const [estado, acao, pendente] = useActionState<EstadoLogin, FormData>(entrar, {});
  return (
    <main className="login">
      <form action={acao} className="login-cartao">
        <h1>Entrar no Agentico</h1>
        <label>
          E-mail
          <input name="email" type="email" autoComplete="username" required />
        </label>
        <label>
          Senha
          <input name="senha" type="password" autoComplete="current-password" required />
        </label>
        {estado.erro ? (
          <p role="alert" className="campo-erro">
            {estado.erro}
          </p>
        ) : null}
        <button type="submit" className="botao botao-principal" disabled={pendente}>
          {pendente ? "Entrando…" : "Entrar"}
        </button>
      </form>
    </main>
  );
}
