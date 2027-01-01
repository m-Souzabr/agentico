import { Botao } from "@/components/Botao";
import { LinhasDeFundo } from "@/components/LinhasDeFundo";
import { useActionState } from "react";
import { Navigate, useLocation, useSearchParams } from "react-router";
import { ErroDaApi } from "@/lib/api";
import { useSessao } from "@/lib/sessao";

/** Depois do login: o painel (fora do React) só quando pedido por ele; senão, a página de onde a pessoa veio. */
export function destino(proximo: string | null, de: unknown): { fora: boolean; caminho: string } {
  if (proximo === "/admin/") return { fora: true, caminho: proximo };
  const interno = typeof de === "string" && de.startsWith("/") && !de.startsWith("//") && !de.startsWith("/login");
  return { fora: false, caminho: interno ? de : "/" };
}

export function Login() {
  const { estado, usuario, expirou, entrar } = useSessao();
  const [parametros] = useSearchParams();
  const local = useLocation() as { state: { de?: string } | null };
  const vai = destino(parametros.get("proximo"), local.state?.de);
  const [erro, acao, pendente] = useActionState<string | null, FormData>(async (_anterior, dados) => {
    const email = String(dados.get("email") ?? "").trim();
    const senha = String(dados.get("senha") ?? "");
    if (!email || !senha) return "Informe o e-mail e a senha";
    try {
      await entrar(email, senha);
      if (vai.fora) window.location.assign(vai.caminho);
      return null;
    } catch (e) {
      return e instanceof ErroDaApi ? e.message : "Não foi possível concluir";
    }
  }, null);
  if (usuario && !vai.fora) return <Navigate to={vai.caminho} replace />;
  return (
    <main className="login">
      <title>Entrar · Agentico</title>
      <div className="login-frase">
        <LinhasDeFundo />
        <p>O que a reforma tributária muda para cada cliente do escritório, e o que fazer a respeito.</p>
        <p className="credito-foto">Foto: Rodolfo Stuckert, CC BY 3.0, escurecida</p>
      </div>
      <form action={acao} className="login-cartao">
        <h1>Entrar no Agentico</h1>
        {expirou && !erro ? <p role="status">Sua sessão expirou. Entre de novo.</p> : null}
        <label>
          E-mail
          <input name="email" type="email" autoComplete="username" required />
        </label>
        <label>
          Senha
          <input name="senha" type="password" autoComplete="current-password" required />
        </label>
        {erro ? (
          <p role="alert" className="campo-erro">
            {erro}
          </p>
        ) : null}
        <Botao type="submit" disabled={pendente || estado === "carregando"}>
          {pendente ? "Entrando…" : "Entrar"}
        </Botao>
      </form>
    </main>
  );
}
