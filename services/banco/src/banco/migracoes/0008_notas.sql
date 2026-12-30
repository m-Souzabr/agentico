-- Notas fiscais lidas dos XML: dado de origem, imutável, uma vez por cliente e chave de acesso.

CREATE TABLE nota_fiscal (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  documento_id uuid NOT NULL REFERENCES documento (id),
  chave text NOT NULL CHECK (chave ~ '^[0-9A-Z]{43}[0-9]$'),
  modelo text NOT NULL CHECK (modelo IN ('55', '65')),
  serie text NOT NULL,
  numero text NOT NULL,
  emissao date NOT NULL,
  saida boolean,
  emitente text,
  destinatario text,
  situacao text NOT NULL,
  total_produtos numeric(15, 2),
  total_desconto numeric(15, 2),
  total_nota numeric(15, 2),
  total_ibs numeric(15, 2),
  total_cbs numeric(15, 2),
  divergencias jsonb NOT NULL DEFAULT '[]'::jsonb,
  importado_por uuid NOT NULL REFERENCES usuario (id),
  importado_em timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (cliente_id, escritorio_id) REFERENCES cliente (id, escritorio_id),
  CONSTRAINT nota_unica_por_cliente UNIQUE (cliente_id, chave),
  CONSTRAINT nota_fiscal_id_cliente UNIQUE (id, cliente_id, escritorio_id)
);
CREATE INDEX nota_fiscal_emissao ON nota_fiscal (cliente_id, emissao);

CREATE TABLE nota_item (
  nota_id uuid NOT NULL,
  escritorio_id uuid NOT NULL,
  cliente_id uuid NOT NULL,
  numero integer NOT NULL CHECK (numero > 0),
  codigo text NOT NULL,
  descricao text NOT NULL,
  ncm text,
  cfop text,
  valor numeric(15, 2) NOT NULL,
  desconto numeric(15, 2) NOT NULL DEFAULT 0,
  cst_icms text,
  cst_pis text,
  cst_cofins text,
  cst_ibs_cbs text,
  c_class_trib text,
  base_ibs_cbs numeric(15, 2),
  valor_ibs numeric(15, 2),
  valor_cbs numeric(15, 2),
  PRIMARY KEY (nota_id, numero),
  FOREIGN KEY (nota_id, cliente_id, escritorio_id)
    REFERENCES nota_fiscal (id, cliente_id, escritorio_id)
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['nota_fiscal', 'nota_item'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY %I ON %I USING (escritorio_id = app_escritorio()'
      ' AND (app_cliente() IS NULL OR cliente_id = app_cliente()))'
      ' WITH CHECK (escritorio_id = app_escritorio()'
      ' AND (app_cliente() IS NULL OR cliente_id = app_cliente()))',
      t || '_isolada', t);
    EXECUTE format('GRANT SELECT, INSERT ON %I TO agentico_app', t);
  END LOOP;
END $$;

-- Nota lida é dado de origem: não se altera nem se apaga (sem UPDATE/DELETE para o app, e o gatilho vale para todos).
CREATE FUNCTION proteger_nota() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Nota fiscal importada é preservada e não pode ser alterada nem apagada'
    USING ERRCODE = 'integrity_constraint_violation';
END $$;
CREATE TRIGGER nota_fiscal_protegida BEFORE UPDATE OR DELETE ON nota_fiscal
  FOR EACH ROW EXECUTE FUNCTION proteger_nota();
CREATE TRIGGER nota_item_protegido BEFORE UPDATE OR DELETE ON nota_item
  FOR EACH ROW EXECUTE FUNCTION proteger_nota();
