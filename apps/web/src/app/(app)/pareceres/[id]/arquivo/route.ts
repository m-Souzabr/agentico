import { chamar } from "@/lib/api";

/** Baixa o .md pela API, que confere o escritório. O navegador nunca fala direto com ela. */
export async function GET(_req: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/i.test(id)) return new Response("Não encontrado", { status: 404 });
  const r = await chamar(`/pareceres/${id}/arquivo`);
  if (!r.ok) return new Response("Parecer não encontrado", { status: r.status === 404 ? 404 : 502 });
  return new Response(r.body, {
    headers: { "content-type": "text/markdown; charset=utf-8", "content-disposition": r.headers.get("content-disposition") ?? "attachment", "x-content-type-options": "nosniff" },
  });
}
