-- O que identifica o escritório e o contador no parecer entregue ao cliente.

-- Registro no CRC: obrigatório em todo trabalho do contador (Decreto-Lei 9.295/46, art. 20).
ALTER TABLE usuario ADD COLUMN crc text CHECK (length(crc) BETWEEN 1 AND 20);

ALTER TABLE escritorio
  ADD COLUMN logo bytea,
  ADD COLUMN logo_tipo text CHECK (logo_tipo IN ('image/png', 'image/jpeg')),
  ADD CONSTRAINT escritorio_logo_completa CHECK ((logo IS NULL) = (logo_tipo IS NULL)),
  ADD CONSTRAINT escritorio_logo_pequena CHECK (length(logo) <= 512000);
