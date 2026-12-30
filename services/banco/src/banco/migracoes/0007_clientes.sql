-- CNPJ guardado normalizado (sem pontuação, maiúsculas) e único por escritório.
ALTER TABLE cliente
  ADD CONSTRAINT cliente_cnpj_formato CHECK (cnpj IS NULL OR cnpj ~ '^[0-9A-Z]{12}[0-9]{2}$');
CREATE UNIQUE INDEX cliente_cnpj_unico ON cliente (escritorio_id, cnpj) WHERE cnpj IS NOT NULL;
CREATE INDEX cliente_nome_busca ON cliente (escritorio_id, lower(nome));
