-- Assistente, análise da carteira, tarefas, orientações e pareceres que nascem dos workflows.

-- Quem compra do cliente: só se pergunta quando não há nota emitida importada.
ALTER TABLE cliente ADD COLUMN compradores text
  CHECK (compradores IN ('empresas', 'meio_a_meio', 'consumidores'));

-- O que os leitores tiraram de um arquivo enviado na página do cliente, para refazer os números.
CREATE TABLE cliente_leitura (
  documento_id uuid PRIMARY KEY REFERENCES documento (id),
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  nome text NOT NULL,
  tipo text NOT NULL CHECK (tipo IN ('balancete', 'pgdas', 'faturamento')),
  competencia date NOT NULL CHECK (extract(day FROM competencia) = 1),
  dados jsonb NOT NULL,
  criado_em timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id)
);

-- Número lido na página do cliente não tem importação; há no máximo uma linha dessas por mês.
ALTER TABLE cliente_mes DROP CONSTRAINT cliente_mes_pkey;
ALTER TABLE cliente_mes ALTER COLUMN importacao_id DROP NOT NULL;
CREATE UNIQUE INDEX cliente_mes_unico ON cliente_mes (cliente_id, competencia, importacao_id)
  NULLS NOT DISTINCT;

-- O trabalho do contador: pedir documento, corrigir inconsistência, adequar, acompanhar a lei.
CREATE TABLE tarefa (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL REFERENCES escritorio (id),
  cliente_id uuid,  -- vazio na tarefa do escritório
  tipo text NOT NULL CHECK (tipo IN ('documento', 'inconsistencia', 'adequacao', 'legislacao', 'outra')),
  titulo text NOT NULL CHECK (btrim(titulo) <> '' AND length(titulo) <= 300),
  detalhe text NOT NULL DEFAULT '' CHECK (length(detalhe) <= 4000),
  prazo date,
  estado text NOT NULL DEFAULT 'aberta' CHECK (estado IN ('aberta', 'concluida', 'dispensada')),
  chave text,  -- identifica a tarefa criada pelo app, para não repetir
  criado_por uuid REFERENCES usuario (id),  -- vazio quando foi o monitoramento
  criado_em timestamptz NOT NULL DEFAULT now(),
  encerrada_por uuid REFERENCES usuario (id),
  encerrada_em timestamptz,
  UNIQUE (escritorio_id, chave),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id),
  CHECK ((estado = 'aberta') = (encerrada_em IS NULL))
);
CREATE INDEX tarefa_abertas ON tarefa (escritorio_id, prazo) WHERE estado = 'aberta';

-- O que o escritório orientou ao cliente. É registro: não muda nem some.
CREATE TABLE orientacao (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  texto text NOT NULL CHECK (btrim(texto) <> '' AND length(texto) <= 10000),
  origem text NOT NULL CHECK (origem IN ('contador', 'assistente', 'plano')),
  criado_por uuid NOT NULL REFERENCES usuario (id),
  criado_em timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id)
);
CREATE FUNCTION proteger_orientacao() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Orientação registrada não muda nem se apaga'
    USING ERRCODE = 'integrity_constraint_violation';
END $$;
CREATE TRIGGER orientacao_protegida BEFORE UPDATE OR DELETE ON orientacao
  FOR EACH ROW EXECUTE FUNCTION proteger_orientacao();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['cliente_leitura', 'tarefa', 'orientacao'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY %I ON %I USING (escritorio_id = app_escritorio()'
      ' AND (app_cliente() IS NULL OR cliente_id = app_cliente()))'
      ' WITH CHECK (escritorio_id = app_escritorio()'
      ' AND (app_cliente() IS NULL OR cliente_id = app_cliente()))',
      t || '_isolada', t);
  END LOOP;
END $$;
GRANT SELECT, INSERT ON cliente_leitura, orientacao TO agentico_app;
GRANT SELECT, INSERT, UPDATE ON tarefa TO agentico_app;

-- Pergunta geral ao assistente não tem cliente. Em sessão presa a um cliente ela não aparece.
ALTER TABLE execucao ALTER COLUMN cliente_id DROP NOT NULL;
ALTER TABLE execucao_evento ALTER COLUMN cliente_id DROP NOT NULL;
-- Com cliente vazio a chave composta não é conferida; esta garante que a execução existe.
ALTER TABLE execucao_evento ADD FOREIGN KEY (execucao_id) REFERENCES execucao (id);
CREATE INDEX execucao_recentes ON execucao (escritorio_id, workflow, criado_em DESC);

-- O parecer sabe de qual workflow nasceu: desfazer a aprovação do workflow o manda para revisão.
ALTER TABLE artefato ADD COLUMN andamento_id uuid,
  ADD FOREIGN KEY (andamento_id, escritorio_id) REFERENCES workflow_andamento (id, escritorio_id);

-- A simulação passou a usar os números lidos dos arquivos: a receita digitada dá lugar ao período.
UPDATE workflow_etapa e SET estado = 'pendente', erro = NULL, nota = NULL, reservada_ate = NULL,
  resultado = '{}'::jsonb, concluida_em = NULL, concluida_por = NULL
  FROM workflow_andamento a
  WHERE a.id = e.andamento_id AND a.workflow IN ('simulacao', 'revisao_notas', 'plano_acao')
    AND a.estado = 'em_andamento';
UPDATE workflow_pergunta SET chave = 'periodo', rotulo = 'Primeiro mês do semestre analisado',
  resposta = NULL, respondida_por = NULL, respondida_em = NULL
  WHERE chave = 'receita_12m';
