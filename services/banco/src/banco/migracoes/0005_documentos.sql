-- Documentos por cliente e competência: original preservado, com hash.

ALTER TABLE documento
  ADD COLUMN competencia date NOT NULL DEFAULT '1900-01-01',
  ADD COLUMN hash_sha256 text NOT NULL DEFAULT '',
  ADD COLUMN tamanho_bytes bigint NOT NULL DEFAULT 0;
ALTER TABLE documento
  ALTER COLUMN competencia DROP DEFAULT,
  ALTER COLUMN hash_sha256 DROP DEFAULT,
  ALTER COLUMN tamanho_bytes DROP DEFAULT;
ALTER TABLE documento
  ADD CONSTRAINT documento_competencia_dia_1 CHECK (extract(day FROM competencia) = 1),
  ADD CONSTRAINT documento_hash_valido CHECK (hash_sha256 ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT documento_tamanho_valido CHECK (tamanho_bytes >= 0),
  ADD CONSTRAINT documento_unico_por_conteudo UNIQUE (cliente_id, competencia, hash_sha256);

-- O original nunca muda nem some do registro.
CREATE FUNCTION proteger_documento() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'O documento original é preservado e não pode ser alterado nem apagado'
    USING ERRCODE = 'integrity_constraint_violation';
END $$;
CREATE TRIGGER documento_protegido BEFORE UPDATE OR DELETE ON documento
  FOR EACH ROW EXECUTE FUNCTION proteger_documento();
