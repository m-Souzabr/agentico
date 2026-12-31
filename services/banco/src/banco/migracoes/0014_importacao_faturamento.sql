-- A importação também recebe o relatório de faturamento dos últimos 12 meses.
ALTER TABLE importacao_arquivo DROP CONSTRAINT importacao_arquivo_tipo_check;
ALTER TABLE importacao_arquivo ADD CONSTRAINT importacao_arquivo_tipo_check
  CHECK (tipo IN ('balancete', 'pgdas', 'faturamento'));
