#!/usr/bin/env bash
# Cadastra regras fiscais de uma planilha CSV no banco de desenvolvimento, sem revisão.
# Uso: npm run regras -- <planilha.csv> --email <acesso>   (rode `npm run dev` antes, ao menos uma vez)
set -euo pipefail
planilha="${1:?Uso: npm run regras -- <planilha.csv> --email <acesso>}"
shift
# O npm troca de pasta: caminho relativo vale a partir de onde o comando foi digitado.
[[ "$planilha" == /* ]] || planilha="${INIT_CWD:-$PWD}/$planilha"
cd "$(dirname "$0")/.."

if [[ -f .env ]]; then set -a; . ./.env; set +a; fi
export AGENTICO_AMBIENTE="${AGENTICO_AMBIENTE:-desenvolvimento}"
export AGENTICO_DATABASE_URL="${AGENTICO_DATABASE_URL:-postgresql://localhost/agentico_dev}"
[[ "$AGENTICO_AMBIENTE" == "desenvolvimento" ]] || { echo "Este comando é só para desenvolvimento" >&2; exit 1; }
[[ -x .venv/bin/python ]] || { echo "Rode npm run dev antes, para instalar e criar o banco" >&2; exit 1; }

exec .venv/bin/python services/api/manage.py importar_regras "$planilha" "$@"
