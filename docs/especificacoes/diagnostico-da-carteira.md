# Especificação: diagnóstico da carteira

**Issue:** #36
**Responsável:** agente programador · **Revisão:** Marcio

## Problema
O contador não sabe por qual cliente começar: quem ganha, quem perde e quem tem uma decisão com prazo.

## Comportamento esperado
1. **Clientes** (agente): conta a carteira por regime, sem digitação.
2. **Completar** (decisão): pede o primeiro mês do semestre analisado e só o que o cadastro e as notas não mostram:
   o regime de quem está sem ele e quem compra dos clientes do Simples sem nota emitida importada.
   "Não sei" é resposta: o cliente fica sem estimativa.
3. **Impacto** (agente): situação, valor em seis meses, prazo, confiança, ressalvas e memória de cálculo por cliente.
4. **Prioridades** (decisão): subir ou descer clientes e aprovar. A ordem aprovada passa a valer na Carteira;
   desfazer a aprovação tira a ordem de lá.

- A ordem sugerida põe primeiro quem tem valor em jogo, pelo prazo e depois pelo maior valor; em seguida quem não
  muda e, no fim, quem está sem estimativa.
- Falha ou falta de dado em um cliente fica só nele, com o motivo.
- Mudar uma resposta depois do cálculo pede outro cálculo. A ordem ajustada continua se a carteira for a mesma.
- Nenhum modelo de IA participa. O resultado guarda só totais calculados no servidor.

## Como a estimativa é feita (a validar por Marcio)
Médias mensais dos últimos 12 meses importados, vezes 6.

- **Presumido e real:** PIS e Cofins de hoje menos CBS e IBS (vendas menos compras). Positivo: ganha.
- **Simples:** valor de recolher CBS e IBS fora do DAS = crédito das compras − imposto a mais sobre as vendas a
  consumidores. Imposto a mais = alíquota de CBS e IBS menos a parte de PIS e Cofins no DAS, lida do PGDAS-D. Sobre
  vendas a empresas ele não pesa, porque vira crédito de quem compra. Positivo: precisa decidir. Negativo: ficar
  no DAS é melhor, sem valor em jogo.

Supõe: crédito sobre todas as compras; nenhuma redução setorial; preço e volume iguais; toda empresa compradora
aproveita o crédito (o regime de cada comprador entra com a #80). A tela mostra essas ressalvas.

**Confiança:** alta com 12 meses de receita e de compras, sem aproximação e com balancetes que fecham; média com 3
ou mais; baixa com menos.

## Regras fiscais envolvidas
Nenhum número está no código. Sem regra **revisada** na tabela, o cliente aparece "sem estimativa" e a tela diz qual falta:

| Tributo | Chave | O que é |
| --- | --- | --- |
| `CBS`, `IBS` | `aliquota` | Vigente no primeiro mês do semestre analisado |
| `PIS`, `COFINS` | `presumido.aliquota`, `real.aliquota` | Vigente no último mês importado |
| `SIMPLES` | `opcao_regular.janela` | A vigência **é** a janela de opção; o fim dela é o prazo. O valor não é usado |

Regra própria de um cliente (por exemplo, alíquota reduzida) tem preferência sobre a geral.
A data de início da CBS e a janela de março seguem com a incerteza descrita em `docs/fiscal/inicio-cbs-ibs.md`.

## Fora do escopo
- O parecer e a comparação completa dentro e fora do DAS (#35), com repasse de preço.
- Regime de cada comprador e fornecedor (#80).

## Como testar
- `services/calculo/tests/test_motor.py`: as duas contas, com alíquotas fictícias.
- `services/api/tests/test_diagnostico.py`: perguntas, impacto, falta de dado, falha isolada, ordem e aprovação.
- `apps/web/src/paginas/Diagnostico.test.tsx`: as quatro etapas e a Carteira.
