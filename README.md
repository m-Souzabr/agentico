# Agentico

Uma plataforma de inteligência tributária para escritórios contábeis, que utiliza IA para interpretar a Reforma Tributária, identificar impactos na carteira de clientes e transformar informações em ações práticas.

App que responde: o que a reforma tributária muda para cada cliente do escritório e o que fazer a respeito. O plano completo está na issue #1.

## Estrutura
- `apps/web`: interface em React com TypeScript, montada pelo Vite
- `services/api`: servidor em Django, com a API, o login e o painel administrativo
- `services/leitores`: leitores de XML e SPED
- `services/calculo`: motor de cálculo em Python, sem IA
- `services/banco`: esquema PostgreSQL com segurança por linha (isolamento por escritório e cliente)
- `services/agente`: agente com a Responses API da OpenAI; o servidor decide e executa as ferramentas
- `docs/especificacoes`: uma especificação curta por entrega (use `MODELO.md`)

## Rodar localmente
Requisitos: Node 22.22 ou superior, Python 3.12 ou superior e um PostgreSQL local (16 ou 17).

```bash
cp .env.example .env   # opcional; ajuste a URL do banco se ele pedir usuário
npm run dev            # http://localhost:3000
```

Este comando instala o que faltar, cria o banco, aplica as migrações, cria um acesso de teste
(`teste@agentico.local`, senha `desenvolvimento`) e sobe o Django e a interface juntos. O Node só monta e testa a
interface: em produção quem atende é o Django.

### Base visual
`apps/web` usa as cores do protótipo, com tema claro e escuro. O menu lateral é agrupado por tarefa (Acompanhar,
Reunir dados, Analisar e entregar, Configurar) e no celular abre por um botão. Os componentes vêm do shadcn/ui
(`src/components/ui`), e toda ação que apaga dados pede confirmação.
Botões de salvar e avançar vão sempre na barra `Acoes`: voltar à esquerda, ação principal por último à direita. Veja os componentes em `/design`.
Cada página tem uma trilha (`Trilha`), as informações são separadas em abas (`Abas`, guardadas no endereço) e os
fluxos em etapas usam o passo a passo (`Passos`).
Cores e pares de texto ficam em `src/design/tokens.ts`; um teste garante contraste mínimo de 4,5:1 em todos.

### Do dado à entrega
O app segue a ordem do trabalho do contador:
1. **Diagnóstico**: a relação de empresas, balancetes, PGDAS-D, faturamento e notas entram por arquivo.
2. **Análise**: a Carteira (`GET /api/carteira/analise`) estima o efeito da reforma no próximo semestre de cada cliente e
   diz o que olhar: atenção agora, impacto alto, rever preço, rever regime, revisão tributária ou falta de dados.
3. **Recomendações**: os workflows de simulação, revisão das notas e plano de ação propõem; o contador decide item a item.
4. **Entrega**: a simulação aprovada vira o relatório do cliente em Pareceres, que imprime ou salva em PDF.
5. **Acompanhamento**: a análise é refeita a cada consulta, e as Tarefas mostram o que falta, o que está inconsistente e o
   que saiu na Receita Federal.

`api.analise` liga o banco ao motor: usa a média dos últimos 12 meses, só regras revisadas, e diz a confiança e as
suposições. Supõe crédito sobre todas as compras, nenhuma redução de alíquota, e deixa ICMS e ISS fora. Sem dado ou sem
regra, o cliente fica "sem estimativa" com o motivo.

### Tarefas e monitoramento
`banco.tarefas` guarda pendências, checklist de adequação e orientações dadas ao cliente (que não mudam depois de
registradas). Abrir a página Tarefas confere os documentos que faltam e as inconsistências. As notícias são ligadas a
clientes por palavra e regime (`api.monitoramento`), sem IA, e cada uma vira no máximo uma tarefa por escritório.
Para isso acontecer todo dia sem ninguém abrir o app, agende `python services/api/manage.py monitorar`.

### Assistente
`/assistente` responde perguntas com `services/agente`. O modelo consulta as normas carregadas, as regras fiscais
revisadas e, se houver cliente, a análise pronta dele, sem nome nem CNPJ. Antes de mostrar, `agente.assistente` descarta
citação que não existe na base e troca por `[valor não conferido]` todo valor em reais ou percentual que não veio de uma
consulta. Fica desligado até as variáveis do `.env.example` serem preenchidas.

A base de leis começa vazia. Quem administra o banco salva a página oficial da norma e roda:
```bash
python services/api/manage.py carregar_norma lei.htm --tipo LC --numero 214 --ano 2025 --ementa "..." \
  --fonte-url https://... --vigencia-inicio AAAA-MM-DD    # confira o que leu e repita com --gravar
```

### Relatórios do Domínio
Balancete, razão e plano de contas são enviados na página do cliente, seção "Arquivos", botão "Enviar arquivos". O app não entra no
Domínio nem guarda a senha: a troca é por arquivo. `leitores.dominio` lê o arquivo, e `api.dominio` confere
empresa (CNPJ do cliente), período, débito igual a crédito e cada linha; só o arquivo que passa em tudo entra na
pasta do cliente, e os erros vêm explicados por linha. O balancete em Excel (.xls ou .xlsx) usa o leitor conferido
com arquivos reais. **No razão e no plano de contas o leiaute é suposto**: ao chegar um arquivo real, ajuste os
sinônimos em `leitores/dominio.py`. Em PDF, só o balancete é lido.

### Página Notícias
`/noticias` mostra as notícias da reforma da Receita Federal, a única fonte, como foram publicadas (a licença CC BY-ND 3.0
não permite alterar o texto). `api.noticias` lê o RSS (que é RSS 1.0, apesar do cabeçalho) e, se ele falhar, a
listagem da página; só lê a cada 30 minutos (5 minutos depois de uma falha), e só do `www.gov.br`. As notícias ficam no
banco sem duplicar e sem mudar, então a página continua com o histórico se a fonte cair. Os filtros Prazos e Simples
olham o título e o resumo.
No macOS, o Python do python.org vem sem certificados: se a leitura falhar com `CERTIFICATE_VERIFY_FAILED`, rode o
`Install Certificates.command` dele ou defina `SSL_CERT_FILE=/etc/ssl/cert.pem`.

## Banco de dados
Os testes do banco criam um banco temporário e precisam de um PostgreSQL 17 acessível.
Por padrão usam `postgresql://localhost/postgres`; para outro servidor, defina
`AGENTICO_TEST_DATABASE_URL`.

```bash
cd services/banco
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]" && pytest
```

### Login e papéis
`banco.autenticacao` cuida de cadastro, login, validação e encerramento de sessão. Senhas usam scrypt;
o token da sessão só existe para quem fez login e o banco guarda apenas o hash (validade de 12 horas).
Papéis: administrador, contador responsável e usuário. Só o contador responsável aprova (também
exigido por gatilho no banco); só o administrador publica skills.
A conexão da aplicação deve poder assumir os papéis `agentico_app` e `agentico_auth`.

### Regras fiscais
`banco.regras` guarda tributo, valor, início e fim de vigência, norma e quem revisou. O motor pede a
regra pela data do fato gerador (`regra_vigente`); regra sem revisão do contador responsável nunca é
usada, e a falta de regra interrompe o cálculo. Regra revisada não muda: encerra-se a vigência e
cria-se outra. Nenhuma alíquota ou data fica no código ou no prompt, e este repositório não traz
valores fiscais: eles entram como dados, depois da conferência de Marcio.

Para cadastrar várias de uma vez, use uma planilha CSV (separador `;`, vírgula no decimal, datas dia/mês/ano):

```bash
npm run regras -- caminho/regras.csv --email teste@agentico.local
```

No app, o administrador e o contador responsável enviam a mesma planilha em `/regras/importar` (link "Regras"
no rodapé do menu).

As colunas são `tributo;chave;valor;unidade;vigencia_inicio;vigencia_fim;norma;descricao`. Todas entram sem revisão, e o
contador responsável marca as conferidas em `/admin`. Repetir o comando não duplica nem altera o que já existe.
Prazo, como a janela de opção do Simples, é uma regra de valor 1 e unidade `fator` cuja vigência é a própria janela:
se há regra vigente no dia, a janela está aberta.

### Artefatos .md
`banco.artefatos` guarda cada análise com cliente, competência, fontes, versão das regras usadas,
aprovador e validade. Nasce como rascunho; só o contador responsável aprova; depois de aprovado não muda
(nova análise é nova versão, e a anterior passa a "substituído"). O agente só reutiliza o que está
aprovado e dentro da validade. Se uma regra usada mudar, o artefato vira "revisar" e deixa de ser
reutilizado. `exportar_md` gera o arquivo .md com o cabeçalho.

### Arquivos por cliente
`banco.documentos` recebe o upload por cliente e competência e guarda o original com hash SHA-256.
O original nunca é sobrescrito (gravação única) e o registro não muda nem some. O arquivo só é lido
com a sessão do próprio cliente, e o hash é conferido a cada leitura. Em produção o armazenamento é
`ArmazenamentoS3` (bucket em São Paulo, `sa-east-1`, criptografia no servidor; instale com
`pip install -e ".[s3]"`). Em desenvolvimento use `ArmazenamentoLocal`.

### Agente
`services/agente` roda o laço do agente. O modelo só pede ferramentas; o servidor valida os argumentos
(`cliente_id` nunca vem do modelo) e executa. Cada execução fica ligada a um único cliente, tem modelo
configurável e teto de gasto em dólares (preços por milhão de tokens vêm da configuração), pausa para
aprovação do contador responsável nas ferramentas sensíveis e retoma a partir do histórico guardado
no banco. As chamadas à OpenAI usam `store=False`: nada fica guardado do lado da OpenAI.

```bash
cd services/agente
python3 -m venv .venv && source .venv/bin/activate
pip install -e ../banco -e ".[dev]" && pytest
```
**Dados pessoais e arquivos.** Com um `Mascarador` na configuração, CPF, conta e agência, nomes com rótulo
(Titular, Sócio...) e nomes conhecidos viram códigos estáveis antes de chegar ao modelo, a menos que a
ferramenta declare `precisa_dados_pessoais`. Resultado de arquivo ou site (`conteudo_externo`) entra num envelope
de conteúdo não confiável que o próprio arquivo não consegue fechar, e as instruções avisam o modelo de que
aquilo é dado, não ordem. Ferramentas sensíveis continuam pausando para aprovação do contador.
O mascaramento por padrão é uma camada de redução de risco, não garantia: nomes sem rótulo e fora da lista
conhecida passam, então revise a lista de nomes conhecidos de cada cliente.

Para usar a OpenAI de verdade, defina `OPENAI_API_KEY` e passe `OpenAIResponses()` como modelo.

### Publicação e cópias de segurança
Veja `docs/publicacao.md`: ambientes separados, publicação só com aprovação de Marcio, backup, restauração e
retorno de versão. `cp .env.example .env` para desenvolvimento local.

### Servidor, login e painel
`services/api` é um projeto Django com Django REST Framework, em ASGI (`uvicorn api.asgi:application`). Interface, API
(`/api`) e painel (`/admin`) ficam no mesmo endereço e usam **uma única sessão**: o cookie é assinado, `httpOnly` e só
leva o token de `banco.autenticacao`; validade e encerramento ficam no banco. Toda mudança exige o token de CSRF.

O esquema vem só dos arquivos SQL em `services/banco/src/banco/migracoes`: `manage.py migrate` aplica esses arquivos,
`makemigrations` é desativado e os modelos do Django não gerenciam tabelas. O Django sempre assume o papel
`agentico_app`, e cada pedido ao painel roda em uma transação presa ao escritório de quem entrou. Fora dela, nenhuma
linha aparece.

O painel é do administrador e do contador responsável. Nele se cadastram regras fiscais e o contador marca as que
conferiu; regra revisada não muda mais. Clientes, usuários e normas são só leitura, e documentos, notas e pareceres
não aparecem. Um modelo novo no painel precisa da sua linha em `django_content_type`, por migração.

`GET /api/resposta-de-teste` manda texto aos poucos (`text/event-stream`), como o chat vai fazer; veja em `/design`.
Arquivos vão para `AGENTICO_ARQUIVOS_DIR` (ou S3, com `AGENTICO_S3_BUCKET`).
A página Pareceres lista os artefatos aprovados (os que pedem revisão primeiro), com busca, versão visual lida do próprio .md aprovado (sem recalcular nada) e download do arquivo.
"Abrir versão do cliente" mostra o documento que vai para o cliente final, em HTML pronto para PDF, com ou sem gráficos.
O desenho fica em `services/api/src/api/modelos`; veja `docs/especificacoes/modelo-do-parecer.md`.

Em Clientes, "Importar do Domínio" traz a relação de empresas, os balancetes, o extrato do PGDAS-D e o faturamento, confere e adiciona
os clientes escolhidos. Detalhes em `docs/especificacoes/importar-do-dominio.md`.

### Leitores de arquivos fiscais
`services/leitores` lê XML de NF-e/NFC-e (com CST, cClassTrib e NCM por item, e o grupo IBS/CBS da reforma) e a
EFD ICMS/IPI (SPED), em lote ou ZIP, apontando arquivo inválido ou duplicado e conferindo os totais.
A apuração assistida ainda não é lida, porque o leiaute oficial não está disponível. Detalhes e fontes em
`docs/dados/leitura-xml-sped.md`.

## Workflows

A página **Workflows** (`/workflows`) começa e retoma os quatro workflows. Cada um tem quatro etapas, com
aprovação do contador responsável no fim. A especificação está em
`docs/especificacoes/workflows-e-aprovacao.md`. O trabalho da etapa 2 e o que a aprovação produz ficam em
`api.etapas`. Só a conferência de CBS e IBS ainda não calcula: o leiaute da apuração assistida não foi publicado (#56).

## Conferências (rodam em cada pull request)
```bash
npm run lint && npm run tipos && npm test      # interface
cd services/api && ruff check . && mypy && pytest       # servidor (instale com pip install -e ../banco -e ../leitores -e ../calculo -e ../agente -e ".[dev]")
cd services/calculo && ruff check . && mypy && pytest   # cálculo
```

## Regras
1. Todo número fiscal sai do motor de cálculo, com regras que têm data de vigência.
2. Os casos de referência só mudam com aprovação de Marcio.
3. Nenhum arquivo ou dado de cliente entra neste repositório.
