#!/usr/bin/env bash
# Cópia de segurança do banco: pg_dump em formato custom + hash SHA-256.
# Uso: AGENTICO_DATABASE_URL=... scripts/backup.sh <pasta-de-destino>
# Com AGENTICO_BACKUP_S3=s3://bucket/prefixo, envia também para o S3 de São Paulo (sa-east-1).
set -euo pipefail

destino="${1:?Uso: backup.sh <pasta-de-destino>}"
url="${AGENTICO_DATABASE_URL:?Defina AGENTICO_DATABASE_URL}"
pg_dump_bin="${PG_DUMP:-pg_dump}"

mkdir -p "$destino"
carimbo="$(date -u +%Y%m%dT%H%M%SZ)"
arquivo="$destino/agentico-$carimbo.dump"

"$pg_dump_bin" --format=custom --no-owner --file "$arquivo" "$url"

if command -v sha256sum >/dev/null 2>&1; then
  (cd "$destino" && sha256sum "$(basename "$arquivo")" > "$(basename "$arquivo").sha256")
else
  (cd "$destino" && shasum -a 256 "$(basename "$arquivo")" > "$(basename "$arquivo").sha256")
fi

if [[ -n "${AGENTICO_BACKUP_S3:-}" ]]; then
  aws s3 cp "$arquivo" "${AGENTICO_BACKUP_S3%/}/" --region sa-east-1 --sse AES256
  aws s3 cp "$arquivo.sha256" "${AGENTICO_BACKUP_S3%/}/" --region sa-east-1 --sse AES256
fi

echo "$arquivo"
