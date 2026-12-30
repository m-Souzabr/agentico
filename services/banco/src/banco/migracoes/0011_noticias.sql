-- Notícias da reforma (Receita Federal): conteúdo público, igual para todos os escritórios (sem RLS de
-- propósito). O texto fica como foi publicado: a licença (CC BY-ND 3.0) não permite alterá-lo.

CREATE TABLE noticia (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  link text NOT NULL UNIQUE CHECK (link ~ '^https://(www\.)?gov\.br/'),
  titulo text NOT NULL CHECK (btrim(titulo) <> ''),
  resumo text NOT NULL DEFAULT '',
  publicada_em timestamptz NOT NULL,
  assunto text,
  fonte text NOT NULL DEFAULT 'Receita Federal',
  origem text NOT NULL CHECK (origem IN ('rss', 'listagem')),
  vista_em timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX noticia_recentes ON noticia (publicada_em DESC);

-- Uma única linha: quando se tentou e quando se conseguiu ler a fonte, e por que falhou.
CREATE TABLE leitura_noticias (
  id boolean PRIMARY KEY DEFAULT true CHECK (id),
  ultima_tentativa timestamptz,
  ultima_leitura timestamptz,
  origem text,
  falha text
);
INSERT INTO leitura_noticias DEFAULT VALUES;

GRANT SELECT, INSERT ON noticia TO agentico_app;
GRANT SELECT, UPDATE ON leitura_noticias TO agentico_app;

-- Notícia guardada não muda nem some: o histórico fica, e o feed só traz as 15 mais recentes.
CREATE FUNCTION proteger_noticia() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Notícia guardada não muda nem se apaga'
    USING ERRCODE = 'integrity_constraint_violation';
END $$;
CREATE TRIGGER noticia_protegida BEFORE UPDATE OR DELETE ON noticia
  FOR EACH ROW EXECUTE FUNCTION proteger_noticia();
