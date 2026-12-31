-- Importação de clientes a partir do Domínio: relação de empresas, balancetes, conferência e
-- entrada na carteira. Fica no banco para a pessoa poder sair e voltar.

-- Desfazer a entrada tira o cliente da carteira sem apagar nada: documento original é preservado.
ALTER TABLE cliente ADD COLUMN arquivado_em timestamptz;

CREATE TABLE importacao (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL REFERENCES escritorio (id),
  estado text NOT NULL DEFAULT 'aberta' CHECK (estado IN ('aberta', 'adicionada', 'descartada')),
  criado_por uuid NOT NULL REFERENCES usuario (id),
  criado_em timestamptz NOT NULL DEFAULT now(),
  adicionada_por uuid REFERENCES usuario (id),
  adicionada_em timestamptz,
  UNIQUE (id, escritorio_id),
  CHECK ((estado = 'adicionada') = (adicionada_em IS NOT NULL))
);
-- Uma importação aberta por escritório: retomar em vez de começar outra.
CREATE UNIQUE INDEX importacao_uma_aberta ON importacao (escritorio_id) WHERE estado = 'aberta';

CREATE TABLE importacao_empresa (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  importacao_id uuid NOT NULL,
  escritorio_id uuid NOT NULL,
  cnpj text NOT NULL CHECK (cnpj ~ '^[0-9A-Z]{12}[0-9]{2}$'),
  nome text NOT NULL,
  regime text CHECK (regime IN ('simples', 'presumido', 'real')),
  situacao text NOT NULL DEFAULT '',
  origem text NOT NULL,
  escolhida boolean NOT NULL,
  cliente_id uuid,  -- preenchido na entrada na carteira
  entrou_agora boolean NOT NULL DEFAULT false,  -- só estes saem ao desfazer
  UNIQUE (importacao_id, cnpj),
  UNIQUE (id, importacao_id, escritorio_id),
  FOREIGN KEY (importacao_id, escritorio_id) REFERENCES importacao (id, escritorio_id),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id)
);

CREATE TABLE importacao_arquivo (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  importacao_id uuid NOT NULL,
  escritorio_id uuid NOT NULL,
  empresa_id uuid,  -- vazio quando o arquivo não diz de quem é
  nome text NOT NULL,
  tipo text NOT NULL CHECK (tipo IN ('balancete', 'pgdas')),
  competencia date NOT NULL CHECK (extract(day FROM competencia) = 1),
  empresa_no_arquivo text NOT NULL,
  hash_sha256 text NOT NULL CHECK (hash_sha256 ~ '^[0-9a-f]{64}$'),
  caminho text NOT NULL,
  dados jsonb NOT NULL,  -- o que foi lido, com a origem de cada valor
  UNIQUE (importacao_id, hash_sha256),
  UNIQUE (importacao_id, empresa_id, tipo, competencia),
  FOREIGN KEY (importacao_id, escritorio_id) REFERENCES importacao (id, escritorio_id),
  FOREIGN KEY (empresa_id, importacao_id, escritorio_id)
    REFERENCES importacao_empresa (id, importacao_id, escritorio_id)
);

-- O que a pessoa disse de uma conta duvidosa. Vale para os próximos meses da mesma empresa.
CREATE TABLE conta_resposta (
  escritorio_id uuid NOT NULL REFERENCES escritorio (id),
  cnpj text NOT NULL,
  codigo text NOT NULL,
  nome text NOT NULL,
  resposta text NOT NULL CHECK (resposta IN ('venda', 'outra_receita')),
  respondida_por uuid NOT NULL REFERENCES usuario (id),
  respondida_em timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (escritorio_id, cnpj, codigo, nome)
);

-- Receita, compras e folha do cliente por mês. Vazio é "não sei", nunca zero.
CREATE TABLE cliente_mes (
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  competencia date NOT NULL CHECK (extract(day FROM competencia) = 1),
  importacao_id uuid NOT NULL,
  receita numeric(15, 2),
  compras numeric(15, 2),
  folha numeric(15, 2),
  detalhes jsonb NOT NULL,  -- origem, aproximações e avisos
  criado_em timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (cliente_id, competencia, importacao_id),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id),
  FOREIGN KEY (importacao_id, escritorio_id) REFERENCES importacao (id, escritorio_id)
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['importacao', 'importacao_empresa', 'importacao_arquivo', 'conta_resposta', 'cliente_mes']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
  END LOOP;
  -- Estas falam de várias empresas: não aparecem em sessão presa a um cliente.
  FOREACH t IN ARRAY ARRAY['importacao', 'importacao_empresa', 'importacao_arquivo', 'conta_resposta']
  LOOP
    EXECUTE format(
      'CREATE POLICY %I ON %I USING (escritorio_id = app_escritorio() AND app_cliente() IS NULL)'
      ' WITH CHECK (escritorio_id = app_escritorio() AND app_cliente() IS NULL)',
      t || '_isolada', t);
  END LOOP;
END $$;
CREATE POLICY cliente_mes_isolado ON cliente_mes
  USING (escritorio_id = app_escritorio() AND (app_cliente() IS NULL OR cliente_id = app_cliente()))
  WITH CHECK (escritorio_id = app_escritorio() AND (app_cliente() IS NULL OR cliente_id = app_cliente()));

GRANT SELECT, INSERT, UPDATE ON importacao, importacao_empresa, conta_resposta TO agentico_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON importacao_arquivo TO agentico_app;
GRANT SELECT, INSERT, DELETE ON cliente_mes TO agentico_app;
