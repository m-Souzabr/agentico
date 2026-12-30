-- Isolamento por escritório e por cliente com segurança por linha (RLS).
-- Toda tabela de negócio carrega escritorio_id; as que pertencem a um cliente
-- carregam também cliente_id.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE FUNCTION app_escritorio() RETURNS uuid LANGUAGE sql STABLE AS $$
  SELECT NULLIF(current_setting('app.escritorio_id', true), '')::uuid
$$;

CREATE FUNCTION app_cliente() RETURNS uuid LANGUAGE sql STABLE AS $$
  SELECT NULLIF(current_setting('app.cliente_id', true), '')::uuid
$$;

CREATE TABLE escritorio (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  nome text NOT NULL,
  criado_em timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE usuario (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL REFERENCES escritorio (id),
  email text NOT NULL,
  nome text NOT NULL,
  papel text NOT NULL CHECK (papel IN ('administrador', 'contador_responsavel', 'usuario')),
  criado_em timestamptz NOT NULL DEFAULT now(),
  UNIQUE (escritorio_id, email)
);

CREATE TABLE cliente (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL REFERENCES escritorio (id),
  nome text NOT NULL,
  cnpj text,
  regime text CHECK (regime IN ('simples', 'presumido', 'real')),
  criado_em timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, escritorio_id)
);

-- Tabelas de um cliente: a chave composta impede apontar para cliente de outro escritório.
CREATE TABLE documento (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  nome text NOT NULL,
  tipo text NOT NULL,
  caminho text NOT NULL,
  criado_em timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id)
);

CREATE TABLE execucao (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  workflow text NOT NULL,
  estado text NOT NULL DEFAULT 'em_andamento',
  criado_em timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id)
);

CREATE TABLE artefato (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  execucao_id uuid REFERENCES execucao (id),
  titulo text NOT NULL,
  conteudo_md text NOT NULL,
  validade date,
  criado_em timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id)
);

CREATE TABLE aprovacao (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  artefato_id uuid NOT NULL REFERENCES artefato (id),
  usuario_id uuid NOT NULL REFERENCES usuario (id),
  decisao text NOT NULL CHECK (decisao IN ('aprovado', 'rejeitado')),
  criado_em timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id)
);

-- Regras fiscais: do escritório; cliente_id só quando a regra vale para um cliente.
CREATE TABLE regra (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL REFERENCES escritorio (id),
  cliente_id uuid,
  codigo text NOT NULL,
  descricao text NOT NULL,
  vigencia_inicio date NOT NULL,
  vigencia_fim date,
  criado_em timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id)
);

-- Segurança por linha: vale também para o dono das tabelas (FORCE).
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['usuario','cliente','documento','execucao','artefato','aprovacao','regra']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
  END LOOP;
END $$;

ALTER TABLE escritorio ENABLE ROW LEVEL SECURITY;
ALTER TABLE escritorio FORCE ROW LEVEL SECURITY;
CREATE POLICY escritorio_proprio ON escritorio
  USING (id = app_escritorio()) WITH CHECK (id = app_escritorio());

CREATE POLICY usuario_isolado ON usuario
  USING (escritorio_id = app_escritorio()) WITH CHECK (escritorio_id = app_escritorio());

-- Cliente: com escopo de cliente na sessão, só o próprio cliente aparece.
CREATE POLICY cliente_isolado ON cliente
  USING (escritorio_id = app_escritorio() AND (app_cliente() IS NULL OR id = app_cliente()))
  WITH CHECK (escritorio_id = app_escritorio() AND (app_cliente() IS NULL OR id = app_cliente()));

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['documento','execucao','artefato','aprovacao']
  LOOP
    EXECUTE format(
      'CREATE POLICY %I ON %I USING (escritorio_id = app_escritorio()'
      ' AND (app_cliente() IS NULL OR cliente_id = app_cliente()))'
      ' WITH CHECK (escritorio_id = app_escritorio()'
      ' AND (app_cliente() IS NULL OR cliente_id = app_cliente()))',
      t || '_isolado', t);
  END LOOP;
END $$;

-- Regra: com escopo de cliente, vê as regras gerais do escritório e as do próprio cliente.
CREATE POLICY regra_isolada ON regra
  USING (escritorio_id = app_escritorio()
         AND (app_cliente() IS NULL OR cliente_id IS NULL OR cliente_id = app_cliente()))
  WITH CHECK (escritorio_id = app_escritorio()
         AND (app_cliente() IS NULL OR cliente_id IS NULL OR cliente_id = app_cliente()));

-- Papel da aplicação: sem bypass de RLS, sem direito de alterar o esquema.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agentico_app') THEN
    CREATE ROLE agentico_app NOLOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO agentico_app;
REVOKE ALL ON migracao_aplicada FROM agentico_app;
