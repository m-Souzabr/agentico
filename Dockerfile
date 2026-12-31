# Uma imagem só: o Vite monta a interface e o Django a serve junto com a API e o painel.
FROM node:22-slim AS interface
WORKDIR /app
COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/
RUN npm ci
COPY apps/web apps/web
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 AGENTICO_AMBIENTE=producao AGENTICO_INTERFACE_DIR=/app/interface \
    DJANGO_SETTINGS_MODULE=api.settings
COPY services/banco services/banco
COPY services/leitores services/leitores
COPY services/calculo services/calculo
COPY services/agente services/agente
COPY services/api services/api
RUN pip install --no-cache-dir "./services/banco[s3]" ./services/leitores ./services/calculo ./services/agente ./services/api
COPY --from=interface /app/apps/web/dist interface
RUN useradd --system agentico
USER agentico
# Um processo só: o limite de tentativas de login fica na memória dele.
CMD ["sh", "-c", "exec uvicorn api.asgi:application --host 0.0.0.0 --port ${PORT:-8000} --no-server-header"]
