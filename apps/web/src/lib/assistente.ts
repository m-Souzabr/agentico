export type Pergunta = {
  id: string;
  cliente_id: string | null;
  cliente_nome: string | null;
  estado: "em_andamento" | "concluida" | "falhou" | "interrompida_por_custo";
  criado_em: string;
  pergunta: string;
  erro: string | null;
};

export type Resposta = {
  resposta: string;
  exemplo: string | null;
  alertas: string[];
  sem_fonte: boolean;
  fundamentacao: { citacao: string; explicacao: string; texto: string; fonte_url: string }[];
};

export type PerguntaCompleta = Pergunta & { resposta: Resposta | null };
export type Conversas = { indisponivel: string | null; normas: number; perguntas: Pergunta[] };

/** Só endereço https vira link: o texto vem de fora. */
export const enderecoSeguro = (url: string) => (/^https:\/\//.test(url) ? url : undefined);
