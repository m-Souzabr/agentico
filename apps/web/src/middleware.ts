import { NextResponse, type NextRequest } from "next/server";

/** Sem cookie de sessão, qualquer página (menos o login) leva ao login. A API confere o token de verdade. */
export function middleware(req: NextRequest) {
  if (!req.cookies.get("agentico_sessao")?.value) {
    return NextResponse.redirect(new URL("/login", req.url));
  }
  return NextResponse.next();
}

export const config = { matcher: ["/((?!login|_next/|favicon.ico).*)"] };
