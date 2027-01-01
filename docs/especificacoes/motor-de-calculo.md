# Especificação: motor de cálculo, por etapas

**Issue:** #27
**Responsável:** agente programador · **Revisão:** Marcio

## Problema
O app precisa de um cálculo que acerte ao centavo e que se possa conferir passo a passo, sem IA e sem
número fiscal escrito no código. Os casos de referência chegam depois (por Marcio), então o motor cresce
caso a caso.

## Comportamento esperado
- `calculo.calcular(entrada, regras)` devolve `Resultado`: `saidas`, `memoria` (linha a linha),
  `regras_usadas` e `versao_das_regras` (muda se qualquer regra usada mudar).
- Toda alíquota, faixa e parcela vem de `Regra` com vigência, escolhida pela data do fato gerador. Duas regras
  valendo ao mesmo tempo, ou nenhuma, são recusadas com a mensagem de qual falta.
- Operações de hoje: `simples.das` (faixa, alíquota efetiva e DAS) e `regular.apuracao` (IBS e CBS: débito
  menos crédito, com saldo credor).
- Estimativas para a Carteira e o relatório: `diagnostico.regime_normal` (PIS e Cofins de hoje contra CBS e IBS),
  `diagnostico.simples` (efeito de recolher CBS e IBS fora do DAS) e `diagnostico.projecao` (por mês, em 12 meses,
  parte da receita e o reajuste de preço que anula uma perda).
- Valores sempre como texto, nunca `float`. Arredondamento ao centavo, meio para cima, só na saída.
- **Em aberto de propósito**, com erro que diz o motivo e não um chute: início de atividade (RBT12 zerado) e
  receita acima do teto da última faixa (6ª faixa). Dependem da #9.

## O ciclo de iteração
1. Marcio coloca os casos em `services/calculo/casos/*.json`. Cada caso leva as suas regras em
   `entrada.regras`. Não há trava nem aprovação automática: a proteção dos casos (#20) ficou de fora por decisão
   de Marcio.
2. `python -m calculo` (ou `pytest`) roda todos e lista, por caso, o que diverge: `das: esperado X, obtido Y`,
   ou `o motor não calcula este resultado`, ou o motivo do erro.
3. O motor muda até o relatório dizer `N de N casos certos ao centavo`. O caso nunca muda para o motor passar.

Formato de `entrada` (cada operação lê o que precisa):
`operacao`, `fato_gerador` (AAAA-MM-DD), `anexo`, `rbt12`, `receita_mes`, `base_vendas`,
`base_compras_com_credito`, `regras`. Chaves da tabela do Simples: ver `calculo/simples.py`.

## Fora do escopo (próximas iterações)
- **Comparação exata dentro e fora do DAS** (#27; a estimativa já existe): precisa das regras dos casos 25 a 30, da parcela de IBS e CBS
  dentro do DAS e do formato dos casos.
- Teto de 5% do ISS, exportação, repasse de preço e split payment.
- Montar a lista de regras a partir de `banco.regras` (a API faz isso quando o motor for chamado).

## Regras fiscais envolvidas
Nenhuma é escrita no código. Os testes usam uma tabela fictícia, de números redondos, só para provar a mecânica.

## Como testar
- `tests/test_motor.py`: faixas, parcela a deduzir, limite da faixa, vigência, versão das regras, apuração
  regular, entradas erradas e o executor de casos.
- `tests/test_casos_do_motor.py`: um teste por caso de `casos/`.
- `tests/test_casos.py`: o carregador dos casos (formato, ids, valores como texto).

## Pronto quando
- [ ] Todos os casos de referência corretos ao centavo (depende dos casos de Marcio)
- [x] Memória de cálculo linha a linha
- [x] Versão das regras registrada no resultado
- [x] Testes, lint e tipos passam
- [x] Nenhum dado de cliente no repositório
