-- Credenciais e sessões de login. Ficam fora da segurança por linha porque são
-- consultadas antes de se saber o escritório; só o papel agentico_auth as acessa.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agentico_auth') THEN
    CREATE ROLE agentico_auth NOLOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;

CREATE TABLE credencial (
  email text PRIMARY KEY CHECK (email = lower(email)),
  usuario_id uuid NOT NULL UNIQUE REFERENCES usuario (id),
  escritorio_id uuid NOT NULL REFERENCES escritorio (id),
  senha_hash text NOT NULL,
  criado_em timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sessao_login (
  token_hash text PRIMARY KEY,
  usuario_id uuid NOT NULL REFERENCES usuario (id),
  escritorio_id uuid NOT NULL REFERENCES escritorio (id),
  criada_em timestamptz NOT NULL DEFAULT now(),
  expira_em timestamptz NOT NULL,
  encerrada_em timestamptz
);

REVOKE ALL ON credencial, sessao_login FROM PUBLIC, agentico_app;
GRANT SELECT, INSERT, UPDATE ON credencial, sessao_login TO agentico_auth;

-- Só o contador responsável aprova, também no banco.
CREATE FUNCTION exigir_contador_responsavel() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM usuario WHERE id = NEW.usuario_id AND papel = 'contador_responsavel'
  ) THEN
    RAISE EXCEPTION 'Só o contador responsável pode aprovar'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER aprovacao_so_contador_responsavel
  BEFORE INSERT OR UPDATE ON aprovacao
  FOR EACH ROW EXECUTE FUNCTION exigir_contador_responsavel();
