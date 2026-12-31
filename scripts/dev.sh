#!/usr/bin/env bash
# Sobe tudo para desenvolvimento: dependências, banco, migrações, Django e interface.
# Uso: npm run dev   (pare com Ctrl+C)
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -f .env ]]; then set -a; . ./.env; set +a; fi
export AGENTICO_AMBIENTE="${AGENTICO_AMBIENTE:-desenvolvimento}"
export AGENTICO_DATABASE_URL="${AGENTICO_DATABASE_URL:-postgresql://localhost/agentico_dev}"
export AGENTICO_ARQUIVOS_DIR="${AGENTICO_ARQUIVOS_DIR:-$PWD/.agentico-arquivos}"
[[ "$AGENTICO_AMBIENTE" == "desenvolvimento" ]] || { echo "Este comando é só para desenvolvimento" >&2; exit 1; }

[[ -x .venv/bin/python ]] || "${PYTHON:-python3}" -m venv .venv
# Só reinstala quando um pyproject muda.
marca=".venv/.dependencias"
atual="$(cat services/{banco,leitores,calculo,agente,api}/pyproject.toml | cksum)"
if [[ "$(cat "$marca" 2>/dev/null || true)" != "$atual" ]]; then
  .venv/bin/python -m pip install -q -e services/banco -e services/leitores -e services/calculo -e services/agente -e services/api
  echo "$atual" > "$marca"
fi
[[ -d node_modules/vite ]] || npm ci

.venv/bin/python - <<'PY'
import os

import psycopg
from banco.ambiente import url_do_banco
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

url = url_do_banco(os.environ)  # recusa banco que pareça de produção
nome = conninfo_to_dict(url)["dbname"]
with psycopg.connect(make_conninfo(url, dbname="postgres"), autocommit=True) as con:
    if not con.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nome,)).fetchone():
        con.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
PY
.venv/bin/python services/api/manage.py migrate
AGENTICO_SENHA=desenvolvimento .venv/bin/python services/api/manage.py criar_acesso --se-vazio \
  --escritorio "Escritório de Teste" --nome "Contador de Teste" --email teste@agentico.local

trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM
.venv/bin/uvicorn api.asgi:application --port 8000 --reload --reload-dir services &
servidor=$!
npm run dev -w apps/web &
interface=$!
echo "Abra http://localhost:3000 (na primeira vez: teste@agentico.local, senha desenvolvimento)"
# Se um dos dois cair, derruba o outro. O bash 3.2 do macOS não tem `wait -n`.
while kill -0 "$servidor" 2>/dev/null && kill -0 "$interface" 2>/dev/null; do sleep 1; done
