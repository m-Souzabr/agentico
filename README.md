# Agentico

App que responde: o que a reforma tributária muda para cada cliente do escritório e o que fazer a respeito. O plano completo está na issue #1.

## Estrutura
- `apps/web`: interface em Next.js com TypeScript
- `services/calculo`: motor de cálculo e leitores em Python, sem IA
- `services/banco`: esquema PostgreSQL com segurança por linha (isolamento por escritório e cliente)
- `services/agente`: agente com a Responses API da OpenAI; o servidor decide e executa as ferramentas
- `docs/especificacoes`: uma especificação curta por entrega (use `MODELO.md`)

## Rodar localmente
Requisitos: Node 22 ou superior e Python 3.12 ou superior.

```bash
# interface
npm install
npm run dev            # http://localhost:3000

# motor de cálculo
cd services/calculo
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

### Base visual
`apps/web` reproduz o protótipo: menu lateral de seis páginas (Carteira, Notícias, Workflows, Clientes,
Pareceres, Domínio) com a página atual marcada, componentes reutilizáveis (botões, filtros, tabela, barra de
impacto, faixa de destaque) e os estados carregando, vazio e erro. Veja todos em `/design`.
Cores e pares de texto ficam em `src/design/tokens.ts`; um teste garante contraste mínimo de 4,5:1 em todos.
Cada página ainda mostra o estado vazio até a sua tarefa chegar.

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

### API e páginas ligadas ao banco
`services/api` (FastAPI) expõe login, clientes e arquivos sobre o banco com RLS; o navegador nunca fala com ela
direto: o Next.js guarda o token num cookie httpOnly e chama a API pelo servidor. Login limita tentativas.
Para rodar localmente: `AGENTICO_DATABASE_URL=... uvicorn api.main:app --port 8000` e, em `apps/web`,
`AGENTICO_API_URL=http://localhost:8000 npm run dev`. Arquivos vão para `AGENTICO_ARQUIVOS_DIR` (ou S3, com `AGENTICO_S3_BUCKET`).
A página Pareceres lista os artefatos aprovados (os que pedem revisão primeiro), com busca, versão visual lida do próprio .md aprovado (sem recalcular nada) e download do arquivo.
A Carteira ainda não mostra impacto em reais: isso depende do motor de cálculo e das regras conferidas pelo contador.

### Leitores de arquivos fiscais
`services/leitores` lê XML de NF-e/NFC-e (com CST, cClassTrib e NCM por item, e o grupo IBS/CBS da reforma) e a
EFD ICMS/IPI (SPED), em lote ou ZIP, apontando arquivo inválido ou duplicado e conferindo os totais.
A apuração assistida ainda não é lida, porque o leiaute oficial não está disponível. Detalhes e fontes em
`docs/dados/leitura-xml-sped.md`.

## Conferências (rodam em cada pull request)
```bash
npm run lint && npm run tipos && npm test      # interface
cd services/calculo && ruff check . && mypy && pytest   # cálculo
```

## Regras
1. Todo número fiscal sai do motor de cálculo, com regras que têm data de vigência.
2. Os casos de referência só mudam com aprovação de Marcio.
3. Nenhum arquivo ou dado de cliente entra neste repositório.
