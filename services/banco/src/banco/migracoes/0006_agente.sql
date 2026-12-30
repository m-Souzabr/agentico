-- Execuções do agente e seu histórico, guardado no banco do app.

ALTER TABLE execucao
  ADD COLUMN modelo text,
  ADD COLUMN teto_custo_usd numeric(12, 4),
  ADD COLUMN custo_usd numeric(12, 6) NOT NULL DEFAULT 0,
  ADD COLUMN usuario_id uuid REFERENCES usuario (id),
  ADD COLUMN atualizada_em timestamptz NOT NULL DEFAULT now(),
  ADD CONSTRAINT execucao_estado_valido CHECK (
    estado IN ('em_andamento', 'aguardando_aprovacao', 'concluida', 'falhou',
               'interrompida_por_custo')
  ),
  ADD CONSTRAINT execucao_unica_por_cliente UNIQUE (id, cliente_id, escritorio_id);

CREATE TABLE execucao_evento (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  execucao_id uuid NOT NULL,
  seq integer NOT NULL,
  tipo text NOT NULL CHECK (tipo IN (
    'mensagem_usuario', 'saida_modelo', 'chamada_ferramenta', 'resultado_ferramenta',
    'aprovacao_pedida', 'aprovacao_decidida', 'interrompida', 'erro')),
  conteudo jsonb NOT NULL,
  tokens_entrada integer NOT NULL DEFAULT 0,
  tokens_saida integer NOT NULL DEFAULT 0,
  custo_usd numeric(12, 6) NOT NULL DEFAULT 0,
  criado_em timestamptz NOT NULL DEFAULT now(),
  UNIQUE (execucao_id, seq),
  FOREIGN KEY (execucao_id, cliente_id, escritorio_id)
    REFERENCES execucao (id, cliente_id, escritorio_id)
);
ALTER TABLE execucao_evento ENABLE ROW LEVEL SECURITY;
ALTER TABLE execucao_evento FORCE ROW LEVEL SECURITY;
CREATE POLICY execucao_evento_isolado ON execucao_evento
  USING (escritorio_id = app_escritorio() AND (app_cliente() IS NULL OR cliente_id = app_cliente()))
  WITH CHECK (escritorio_id = app_escritorio()
              AND (app_cliente() IS NULL OR cliente_id = app_cliente()));
GRANT SELECT, INSERT ON execucao_evento TO agentico_app;

-- O histórico só cresce: evento não muda nem some.
CREATE FUNCTION proteger_evento() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'O histórico da execução não pode ser alterado nem apagado'
    USING ERRCODE = 'integrity_constraint_violation';
END $$;
CREATE TRIGGER execucao_evento_protegido BEFORE UPDATE OR DELETE ON execucao_evento
  FOR EACH ROW EXECUTE FUNCTION proteger_evento();
