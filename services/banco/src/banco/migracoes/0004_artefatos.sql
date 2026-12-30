-- Artefatos .md versionados: análises aprovadas que o agente pode reutilizar.

ALTER TABLE artefato
  ADD COLUMN grupo_id uuid NOT NULL DEFAULT gen_random_uuid(),
  ADD COLUMN versao integer NOT NULL DEFAULT 1,
  ADD COLUMN competencia date,
  ADD COLUMN fontes jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN estado text NOT NULL DEFAULT 'rascunho'
    CHECK (estado IN ('rascunho', 'aprovado', 'revisar', 'substituido')),
  ADD COLUMN aprovado_por uuid REFERENCES usuario (id),
  ADD COLUMN aprovado_em timestamptz,
  ADD CONSTRAINT artefato_versao_unica UNIQUE (grupo_id, versao),
  ADD CONSTRAINT artefato_competencia_dia_1
    CHECK (competencia IS NULL OR extract(day FROM competencia) = 1),
  ADD CONSTRAINT artefato_aprovacao_completa
    CHECK ((estado = 'rascunho') = (aprovado_por IS NULL) AND (aprovado_por IS NULL) = (aprovado_em IS NULL));

-- Regras usadas por cada artefato: sua versão fica registrada no cabeçalho.
CREATE TABLE artefato_regra (
  artefato_id uuid NOT NULL REFERENCES artefato (id) ON DELETE CASCADE,
  regra_id uuid NOT NULL REFERENCES regra (id),
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  tributo text NOT NULL,
  chave text NOT NULL,
  versao_regra text NOT NULL,
  PRIMARY KEY (artefato_id, regra_id),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id)
);
ALTER TABLE artefato_regra ENABLE ROW LEVEL SECURITY;
ALTER TABLE artefato_regra FORCE ROW LEVEL SECURITY;
CREATE POLICY artefato_regra_isolada ON artefato_regra
  USING (escritorio_id = app_escritorio() AND (app_cliente() IS NULL OR cliente_id = app_cliente()))
  WITH CHECK (escritorio_id = app_escritorio()
              AND (app_cliente() IS NULL OR cliente_id = app_cliente()));
GRANT SELECT, INSERT, UPDATE, DELETE ON artefato_regra TO agentico_app;

-- Depois de aprovado, o conteúdo não muda: nova análise é nova versão.
CREATE FUNCTION proteger_artefato() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.estado <> 'rascunho' THEN
      RAISE EXCEPTION 'Artefato aprovado não pode ser apagado'
        USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN OLD;
  END IF;
  IF OLD.estado <> 'rascunho' AND (
    (NEW.titulo, NEW.conteudo_md, NEW.competencia, NEW.fontes, NEW.validade, NEW.cliente_id,
     NEW.escritorio_id, NEW.versao, NEW.grupo_id, NEW.aprovado_por, NEW.aprovado_em)
    IS DISTINCT FROM
    (OLD.titulo, OLD.conteudo_md, OLD.competencia, OLD.fontes, OLD.validade, OLD.cliente_id,
     OLD.escritorio_id, OLD.versao, OLD.grupo_id, OLD.aprovado_por, OLD.aprovado_em)
  ) THEN
    RAISE EXCEPTION 'Artefato aprovado não pode ser alterado; crie uma nova versão'
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF OLD.estado = 'substituido' AND NEW.estado <> 'substituido' THEN
    RAISE EXCEPTION 'Artefato substituído não volta a valer'
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER artefato_protegido BEFORE UPDATE OR DELETE ON artefato
  FOR EACH ROW EXECUTE FUNCTION proteger_artefato();

-- Regra que valeria para a chave na data, como o motor a escolheria.
CREATE FUNCTION regra_vigente_id(
  p_escritorio uuid, p_cliente uuid, p_tributo text, p_chave text, p_data date
) RETURNS uuid LANGUAGE sql STABLE AS $$
  SELECT id FROM regra
  WHERE escritorio_id = p_escritorio AND tributo = p_tributo AND chave = p_chave
    AND revisado_por IS NOT NULL
    AND vigencia_inicio <= p_data AND (vigencia_fim IS NULL OR vigencia_fim >= p_data)
    AND (cliente_id IS NULL OR cliente_id = p_cliente)
  ORDER BY cliente_id NULLS LAST LIMIT 1
$$;

-- Mudança de regra marca como "revisar" o artefato aprovado que dependia dela.
CREATE FUNCTION marcar_artefatos_para_revisar() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE artefato a SET estado = 'revisar'
  WHERE a.escritorio_id = NEW.escritorio_id AND a.estado = 'aprovado'
    AND a.competencia IS NOT NULL
    AND EXISTS (
      SELECT 1 FROM artefato_regra ar
      WHERE ar.artefato_id = a.id AND ar.tributo = NEW.tributo AND ar.chave = NEW.chave
        AND (
          regra_vigente_id(a.escritorio_id, a.cliente_id, ar.tributo, ar.chave, a.competencia)
            IS DISTINCT FROM ar.regra_id
          OR regra_vigente_id(a.escritorio_id, a.cliente_id, ar.tributo, ar.chave,
               (a.competencia + interval '1 month - 1 day')::date)
            IS DISTINCT FROM ar.regra_id
        )
    );
  RETURN NEW;
END $$;
CREATE TRIGGER regra_muda_artefatos
  AFTER INSERT OR UPDATE ON regra
  FOR EACH ROW WHEN (NEW.revisado_por IS NOT NULL)
  EXECUTE FUNCTION marcar_artefatos_para_revisar();
