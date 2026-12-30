#!/usr/bin/env bash
# Restaura uma cópia em um banco VAZIO. Nunca sobrescreve um banco com dados.
# Uso: AGENTICO_DATABASE_URL=<url do banco de destino, já criado e vazio> \
#        scripts/restaurar.sh <arquivo.dump>
set -euo pipefail

arquivo="${1:?Uso: restaurar.sh <arquivo.dump>}"
url="${AGENTICO_DATABASE_URL:?Defina AGENTICO_DATABASE_URL (banco de destino)}"
pg_restore_bin="${PG_RESTORE:-pg_restore}"
psql_bin="${PSQL:-psql}"

[[ -f "$arquivo" ]] || { echo "Arquivo não encontrado: $arquivo" >&2; exit 2; }

if [[ -f "$arquivo.sha256" ]]; then
  esperado="$(cut -d' ' -f1 "$arquivo.sha256")"
  if command -v sha256sum >/dev/null 2>&1; then
    atual="$(sha256sum "$arquivo" | cut -d' ' -f1)"
  else
    atual="$(shasum -a 256 "$arquivo" | cut -d' ' -f1)"
  fi
  [[ "$esperado" == "$atual" ]] || { echo "Hash da cópia não confere: arquivo corrompido" >&2; exit 3; }
else
  echo "Aviso: sem arquivo .sha256, integridade não conferida" >&2
fi

tabelas="$("$psql_bin" "$url" -Atc "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")"
if [[ "$tabelas" != "0" ]]; then
  echo "O banco de destino não está vazio ($tabelas tabelas). Restaure em um banco novo." >&2
  exit 4
fi

# Papéis são do servidor, não do banco: precisam existir para as permissões voltarem.
"$psql_bin" "$url" -v ON_ERROR_STOP=1 -q <<'SQL'
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agentico_app') THEN
    CREATE ROLE agentico_app NOLOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agentico_auth') THEN
    CREATE ROLE agentico_auth NOLOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;
SQL

"$pg_restore_bin" --no-owner --exit-on-error --dbname "$url" "$arquivo"
echo "Restauração concluída"
