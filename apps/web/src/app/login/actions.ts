"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { COOKIE, entrarNaApi } from "@/lib/api";

export type EstadoLogin = { erro?: string };

export async function entrar(_anterior: EstadoLogin, dados: FormData): Promise<EstadoLogin> {
  const email = String(dados.get("email") ?? "").trim();
  const senha = String(dados.get("senha") ?? "");
  if (!email || !senha) return { erro: "Informe o e-mail e a senha" };
  const r = await entrarNaApi(email, senha);
  if ("erro" in r) return { erro: r.erro };
  (await cookies()).set(COOKIE, r.token, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/", maxAge: 60 * 60 * 12 });
  redirect("/");
}

export async function sair() {
  (await cookies()).delete(COOKIE);
  redirect("/login");
}
