-- Regras fiscais com vigência e revisão. Alíquota e data nunca ficam no código nem no prompt.

CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE regra RENAME COLUMN codigo TO chave;
ALTER TABLE regra
  ADD COLUMN tributo text NOT NULL DEFAULT 'A_DEFINIR',
  ADD COLUMN valor numeric(20, 8) NOT NULL DEFAULT 0,
  ADD COLUMN unidade text NOT NULL DEFAULT 'percentual',
  ADD COLUMN norma text NOT NULL DEFAULT 'A_DEFINIR',
  ADD COLUMN revisado_por uuid REFERENCES usuario (id),
  ADD COLUMN revisado_em timestamptz;
ALTER TABLE regra
  ALTER COLUMN tributo DROP DEFAULT,
  ALTER COLUMN valor DROP DEFAULT,
  ALTER COLUMN unidade DROP DEFAULT,
  ALTER COLUMN norma DROP DEFAULT;

ALTER TABLE regra
  ADD CONSTRAINT regra_tributo_maiusculo CHECK (tributo = upper(tributo) AND tributo <> ''),
  ADD CONSTRAINT regra_unidade_valida CHECK (unidade IN ('percentual', 'reais', 'fator')),
  ADD CONSTRAINT regra_norma_preenchida CHECK (btrim(norma) <> ''),
  ADD CONSTRAINT regra_vigencia_valida
    CHECK (vigencia_fim IS NULL OR vigencia_fim >= vigencia_inicio),
  ADD CONSTRAINT regra_revisao_completa
    CHECK ((revisado_por IS NULL) = (revisado_em IS NULL));

-- Duas regras revisadas da mesma chave não podem valer na mesma data.
ALTER TABLE regra ADD CONSTRAINT regra_sem_sobreposicao EXCLUDE USING gist (
  escritorio_id WITH =,
  tributo WITH =,
  chave WITH =,
  (COALESCE(cliente_id, '00000000-0000-0000-0000-000000000000'::uuid)) WITH =,
  daterange(vigencia_inicio, vigencia_fim, '[]') WITH &&
) WHERE (revisado_por IS NOT NULL);

CREATE INDEX regra_busca ON regra (escritorio_id, tributo, chave, vigencia_inicio);

-- Quem revisa precisa ser contador responsável; regra revisada não muda de valor,
-- de norma nem de início: só se encerra (vigencia_fim) e outra regra assume a data.
CREATE FUNCTION proteger_regra_revisada() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.revisado_por IS NOT NULL AND (TG_OP = 'INSERT' OR OLD.revisado_por IS NULL) THEN
    IF NOT EXISTS (
      SELECT 1 FROM usuario WHERE id = NEW.revisado_por AND papel = 'contador_responsavel'
    ) THEN
      RAISE EXCEPTION 'Só o contador responsável pode revisar regras'
        USING ERRCODE = 'insufficient_privilege';
    END IF;
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.revisado_por IS NOT NULL THEN
    IF (NEW.tributo, NEW.chave, NEW.valor, NEW.unidade, NEW.norma, NEW.vigencia_inicio,
        NEW.cliente_id, NEW.escritorio_id, NEW.revisado_por, NEW.revisado_em)
       IS DISTINCT FROM
       (OLD.tributo, OLD.chave, OLD.valor, OLD.unidade, OLD.norma, OLD.vigencia_inicio,
        OLD.cliente_id, OLD.escritorio_id, OLD.revisado_por, OLD.revisado_em)
       OR (OLD.vigencia_fim IS NOT NULL AND NEW.vigencia_fim IS DISTINCT FROM OLD.vigencia_fim)
    THEN
      RAISE EXCEPTION 'Regra revisada não pode ser alterada; encerre a vigência e crie outra'
        USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN
    IF OLD.revisado_por IS NOT NULL THEN
      RAISE EXCEPTION 'Regra revisada não pode ser apagada'
        USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN OLD;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER regra_protegida
  BEFORE INSERT OR UPDATE OR DELETE ON regra
  FOR EACH ROW EXECUTE FUNCTION proteger_regra_revisada();
