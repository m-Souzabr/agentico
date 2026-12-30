-- Base de normas da reforma: texto oficial com fonte e vigência. É referência pública, igual para
-- todos os escritórios (sem RLS de propósito). O app só lê; quem carrega é o dono do banco.

CREATE EXTENSION IF NOT EXISTS unaccent;
-- unaccent não é IMMUTABLE por padrão; este invólucro permite usá-lo em coluna gerada e índice.
CREATE FUNCTION f_unaccent(text) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT AS
  $$ SELECT public.unaccent('public.unaccent', $1) $$;

CREATE TABLE norma (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tipo text NOT NULL CHECK (tipo = upper(btrim(tipo)) AND tipo <> ''),
  numero text NOT NULL CHECK (numero ~ '^[0-9]+$'),
  ano integer NOT NULL CHECK (ano BETWEEN 1988 AND 2100),
  ementa text NOT NULL CHECK (btrim(ementa) <> ''),
  fonte_url text NOT NULL CHECK (fonte_url ~ '^https://'),
  vigencia_inicio date NOT NULL,
  vigencia_fim date,
  criada_em timestamptz NOT NULL DEFAULT now(),
  CHECK (vigencia_fim IS NULL OR vigencia_fim >= vigencia_inicio),
  UNIQUE (tipo, numero, ano)
);

CREATE TABLE dispositivo (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  norma_id uuid NOT NULL REFERENCES norma (id),
  referencia text NOT NULL CHECK (btrim(referencia) <> ''),
  referencia_norm text NOT NULL CHECK (referencia_norm ~ '^[a-z0-9]+$'),
  texto text NOT NULL CHECK (btrim(texto) <> ''),
  fonte_url text NOT NULL CHECK (fonte_url ~ '^https://'),
  vigencia_inicio date NOT NULL,
  vigencia_fim date,
  busca tsvector GENERATED ALWAYS AS (
    to_tsvector('portuguese', f_unaccent(referencia || ' ' || texto))) STORED,
  CHECK (vigencia_fim IS NULL OR vigencia_fim >= vigencia_inicio),
  UNIQUE (norma_id, referencia_norm)
);
CREATE INDEX dispositivo_busca ON dispositivo USING gin (busca);

GRANT SELECT ON norma, dispositivo TO agentico_app;

-- O texto e a origem não mudam: só se encerra a vigência. Nada se apaga.
CREATE FUNCTION proteger_norma() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Norma não se apaga: encerre a vigência'
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF to_jsonb(NEW) - 'vigencia_fim' IS DISTINCT FROM to_jsonb(OLD) - 'vigencia_fim' THEN
    RAISE EXCEPTION 'O texto e a fonte da norma não mudam: só a vigência pode ser encerrada'
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER norma_protegida BEFORE UPDATE OR DELETE ON norma
  FOR EACH ROW EXECUTE FUNCTION proteger_norma();
CREATE TRIGGER dispositivo_protegido BEFORE UPDATE OR DELETE ON dispositivo
  FOR EACH ROW EXECUTE FUNCTION proteger_norma();
