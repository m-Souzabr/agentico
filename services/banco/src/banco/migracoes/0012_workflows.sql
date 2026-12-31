-- Workflows da reforma: cinco fluxos de quatro etapas, a última é a aprovação do contador.
-- Todo o andamento fica aqui, não na memória do servidor: reiniciar não perde o ponto.

CREATE TABLE workflow_andamento (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL REFERENCES escritorio (id),
  cliente_id uuid,  -- vazio no workflow que olha a carteira inteira
  workflow text NOT NULL CHECK (workflow IN
    ('diagnostico', 'simulacao', 'revisao_notas', 'conferencia', 'plano_acao')),
  estado text NOT NULL DEFAULT 'em_andamento' CHECK (estado IN ('em_andamento', 'aprovado')),
  premissas jsonb NOT NULL DEFAULT '{}'::jsonb,
  versao_premissas integer NOT NULL DEFAULT 1,
  anotacoes text NOT NULL DEFAULT '' CHECK (length(anotacoes) <= 5000),
  criado_por uuid NOT NULL REFERENCES usuario (id),
  criado_em timestamptz NOT NULL DEFAULT now(),
  atualizado_em timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, escritorio_id),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id)
);
-- Um andamento aberto por workflow e cliente: retomar em vez de começar outro igual.
CREATE UNIQUE INDEX workflow_um_aberto_por_cliente ON workflow_andamento
  (escritorio_id, workflow, cliente_id) WHERE estado = 'em_andamento' AND cliente_id IS NOT NULL;
CREATE UNIQUE INDEX workflow_um_aberto_da_carteira ON workflow_andamento
  (escritorio_id, workflow) WHERE estado = 'em_andamento' AND cliente_id IS NULL;

CREATE TABLE workflow_etapa (
  andamento_id uuid NOT NULL,
  escritorio_id uuid NOT NULL,
  cliente_id uuid,
  numero integer NOT NULL CHECK (numero BETWEEN 1 AND 4),
  estado text NOT NULL DEFAULT 'pendente' CHECK (estado IN
    ('pendente', 'em_execucao', 'aguardando_dados', 'concluida', 'falhou', 'indisponivel')),
  resultado jsonb NOT NULL DEFAULT '{}'::jsonb,
  -- De onde veio: arquivos e regras da tabela fiscal (com a versão) usados nesta etapa.
  fontes jsonb NOT NULL DEFAULT '{"arquivos": [], "regras": []}'::jsonb,
  erro text,
  tentativas integer NOT NULL DEFAULT 0,
  reservada_ate timestamptz,  -- até quando um processo "é dono" da tarefa; vencida, outro retoma
  nota text,
  concluida_em timestamptz,
  concluida_por uuid REFERENCES usuario (id),
  PRIMARY KEY (andamento_id, numero),
  FOREIGN KEY (andamento_id, escritorio_id) REFERENCES workflow_andamento (id, escritorio_id)
);

CREATE TABLE workflow_pergunta (
  andamento_id uuid NOT NULL,
  escritorio_id uuid NOT NULL,
  cliente_id uuid,
  chave text NOT NULL,
  rotulo text NOT NULL,
  resposta text,
  respondida_por uuid REFERENCES usuario (id),
  respondida_em timestamptz,
  PRIMARY KEY (andamento_id, chave),
  FOREIGN KEY (andamento_id, escritorio_id) REFERENCES workflow_andamento (id, escritorio_id),
  CHECK ((resposta IS NULL) = (respondida_por IS NULL))
);

-- Quem decidiu o quê e quando. Só cresce: aprovar, devolver, desfazer e perder a aprovação
-- por mudança de premissa ficam todos registrados.
CREATE TABLE workflow_decisao (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seq bigint GENERATED ALWAYS AS IDENTITY,  -- a ordem das decisões, que o relógio não garante
  andamento_id uuid NOT NULL,
  escritorio_id uuid NOT NULL,
  cliente_id uuid,
  decisao text NOT NULL CHECK (decisao IN ('aprovado', 'devolvido', 'desfeito', 'invalidado')),
  usuario_id uuid NOT NULL REFERENCES usuario (id),
  comentario text NOT NULL DEFAULT '' CHECK (length(comentario) <= 2000),
  versao_premissas integer NOT NULL,
  criado_em timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (andamento_id, escritorio_id) REFERENCES workflow_andamento (id, escritorio_id),
  CHECK (decisao NOT IN ('devolvido', 'desfeito') OR btrim(comentario) <> '')
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['workflow_andamento', 'workflow_etapa', 'workflow_pergunta', 'workflow_decisao']
  LOOP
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

GRANT SELECT, INSERT, UPDATE ON workflow_andamento, workflow_etapa, workflow_pergunta TO agentico_app;
GRANT SELECT, INSERT ON workflow_decisao TO agentico_app;

-- Só o contador responsável aprova, devolve ou desfaz a aprovação; isso vale também no banco.
CREATE FUNCTION exigir_contador_na_decisao() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.decisao IN ('aprovado', 'devolvido', 'desfeito') AND NOT EXISTS (
    SELECT 1 FROM usuario WHERE id = NEW.usuario_id AND papel = 'contador_responsavel'
  ) THEN
    RAISE EXCEPTION 'Só o contador responsável pode aprovar, devolver ou desfazer'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER workflow_decisao_so_contador BEFORE INSERT ON workflow_decisao
  FOR EACH ROW EXECUTE FUNCTION exigir_contador_na_decisao();

CREATE FUNCTION proteger_decisao() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'O registro de decisões não pode ser alterado nem apagado'
    USING ERRCODE = 'integrity_constraint_violation';
END $$;
CREATE TRIGGER workflow_decisao_protegida BEFORE UPDATE OR DELETE ON workflow_decisao
  FOR EACH ROW EXECUTE FUNCTION proteger_decisao();

-- Não se aprova com o andamento incompleto: o banco confere, além do app.
CREATE FUNCTION exigir_etapas_prontas_para_aprovar() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.estado = 'aprovado' AND OLD.estado <> 'aprovado' AND (
    SELECT count(*) FROM workflow_etapa
    WHERE andamento_id = NEW.id AND numero < 4 AND estado = 'concluida') <> 3 THEN
    RAISE EXCEPTION 'Só se aprova com as três primeiras etapas concluídas'
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER workflow_aprovacao_completa BEFORE UPDATE ON workflow_andamento
  FOR EACH ROW EXECUTE FUNCTION exigir_etapas_prontas_para_aprovar();
