# Publicação, cópia de segurança e retorno de versão

## Dois ambientes, sem mistura
| | Desenvolvimento | Produção (clientes reais) |
| --- | --- | --- |
| Banco | local, dados fictícios | PostgreSQL gerenciado, conexão criptografada |
| Segredos | `.env` local (fora do git) | só no ambiente `producao` do GitHub |
| Quem publica | ninguém: não existe caminho | fluxo "Publicar em produção", com aprovação de Marcio |

Agentes de desenvolvimento **não têm acesso a dados reais**, por quatro barreiras:
1. Os segredos de produção existem apenas no ambiente `producao` do GitHub; nenhum arquivo do repositório os contém.
2. `banco.ambiente.conectar` recusa, em desenvolvimento, qualquer URL que pareça de nuvem (`*.railway.app`, `*.rlwy.net`, `*.amazonaws.com`) ou que esteja em `AGENTICO_HOSTS_PRODUCAO`; e recusa, em produção, banco local ou conexão sem criptografia.
3. Os testes só abrem bancos temporários locais, com dados fictícios.
4. O repositório é público: nenhum arquivo ou dado de cliente entra nele (`.gitignore` já bloqueia `clientes/` e `.env*`).

## Publicar
1. A mudança entra na `main` por pull request, com a integração contínua verde e Marcio aprovando.
2. Em *Actions → Publicar em produção → Run workflow*, informe a tag ou o commit.
3. O fluxo fica parado até **Marcio aprovar** no ambiente `producao` (só ele é revisor; só a `main` é aceita).
4. Depois da aprovação ele: confere que o commit está na `main` e sem verificações falhando → faz a **cópia de segurança** → aplica as migrações → publica.

O que é publicado é **uma imagem só** (`Dockerfile`): o Vite monta a interface e o Django a serve no mesmo endereço da API (`/api`) e do painel (`/admin`). Depois de subir, a hospedagem confere `/api/saude`.

Variáveis do serviço na hospedagem (o servidor não sobe sem as três primeiras): `AGENTICO_DATABASE_URL`, `AGENTICO_CHAVE_SECRETA` (longa e aleatória; trocá-la encerra todas as sessões), `AGENTICO_ENDERECOS` (domínios do app, separados por vírgula, sem `https://`) e, para guardar os arquivos em São Paulo, `AGENTICO_S3_BUCKET` com as credenciais da AWS. O serviço roda com um processo só, porque o limite de tentativas de login fica na memória dele.

O assistente só liga com `OPENAI_API_KEY`, `AGENTICO_MODELO`, `AGENTICO_PRECO_ENTRADA_USD`, `AGENTICO_PRECO_SAIDA_USD` e `AGENTICO_TETO_PERGUNTA_USD`. O monitoramento diário é um segundo serviço agendado, com a mesma imagem e o comando `python -m django monitorar`.

O primeiro acesso é criado uma vez, com `python services/api/manage.py criar_acesso --escritorio "..." --nome "..." --email ...`, que pede a senha.

Segredos que o ambiente `producao` precisa ter: `AGENTICO_DATABASE_URL`, `RAILWAY_TOKEN`, `AGENTICO_BACKUP_S3` (ex.: `s3://bucket/copias`, bucket em `sa-east-1`), `AWS_ACCESS_KEY_ID` e `AWS_SECRET_ACCESS_KEY`.
**Estado atual:** o ambiente e a regra de aprovação existem; os segredos ainda não foram cadastrados e o fluxo nunca rodou em produção.

## Cópia de segurança
```bash
AGENTICO_DATABASE_URL=... scripts/backup.sh /pasta/de/copias   # gera .dump e .dump.sha256
```
Com `AGENTICO_BACKUP_S3` definido, a cópia também vai para o S3 de São Paulo, criptografada. Recomendado: agendar diariamente e manter a de antes de cada publicação.

## Restaurar
```bash
# 1. crie um banco novo e vazio  2. aponte a URL para ele
AGENTICO_DATABASE_URL=<banco vazio> scripts/restaurar.sh /pasta/agentico-AAAAMMDDTHHMMSSZ.dump
```
O script confere o hash, **recusa banco com dados**, recria os papéis `agentico_app` e `agentico_auth` e restaura esquema, permissões e dados. Isso é testado a cada pull request (`tests/test_backup_restauracao.py`): depois de restaurar, a segurança por linha continua isolando os escritórios.

## Retornar à versão anterior
- **Código:** *Actions → Retornar à versão anterior*, com a tag anterior; exige a mesma aprovação de Marcio. Só servem versões que já têm o `Dockerfile` (a partir da troca para Django); antes disso nada foi publicado.
- **Banco:** migrações só avançam e cada uma é atômica (se uma falha, nada dela fica). Para desfazer o efeito de uma migração já aplicada, restaure a cópia feita antes da publicação em um **banco novo** e aponte o app para ele. Esse caminho é testado (`test_retorno_a_versao_anterior_restaura_o_esquema_e_os_dados`).
- **Regra para migrações:** mudanças em duas etapas (primeiro acrescentar, depois remover), para que a versão anterior do código continue funcionando com o esquema novo.
