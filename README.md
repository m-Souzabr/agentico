# Agentico

App que responde: o que a reforma tributária muda para cada cliente do escritório e o que fazer a respeito. O plano completo está na issue #1.

## Estrutura
- `apps/web`: interface em Next.js com TypeScript
- `services/calculo`: motor de cálculo e leitores em Python, sem IA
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

## Conferências (rodam em cada pull request)
```bash
npm run lint && npm run tipos && npm test      # interface
cd services/calculo && ruff check . && mypy && pytest   # cálculo
```

## Regras
1. Todo número fiscal sai do motor de cálculo, com regras que têm data de vigência.
2. Os casos de referência só mudam com aprovação de Marcio.
3. Nenhum arquivo ou dado de cliente entra neste repositório.
