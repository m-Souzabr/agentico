# Especificação: base dos workflows e aprovação do contador

**Issue:** #34 (base dos quatro workflows) e #33 (etapa de aprovação do contador)
**Responsável:** agente programador · **Revisão:** agente revisor

## Problema
O contador não tem como acompanhar um trabalho do agente do começo ao fim, parar no meio, voltar depois
e saber que nada saiu sem a sua aprovação.

## Comportamento esperado
- A página **Workflows** mostra os quatro workflows (simulação, revisão das notas,
  conferência de CBS e IBS, plano de ação) e o que está em andamento, para retomar.
- Cada workflow tem **4 etapas**: 1 e 2 são do agente, 3 é a conferência do contador, 4 é a aprovação.
- O agente **só pergunta o que não achou** nos arquivos e no cadastro do cliente.
- Etapa do agente roda **em segundo plano**. O estado fica no banco: se o servidor reiniciar, a etapa
  é retomada quando o escritório abre o app. Dá para sair da página sem perder nada.
- **Salvar e sair** guarda as anotações. Qualquer pessoa do escritório retoma.
- **De onde veio**: para cada etapa, os arquivos e as regras fiscais (com a versão da tabela) que ela usou.
- **Aprovação**: só o contador responsável aprova, devolve (com comentário) e desfaz (com motivo).
  Aprovar só é possível com as etapas 1 a 3 concluídas; a tela mostra o motivo quando não dá.
- Mudar uma premissa depois de aprovado **tira a aprovação** e registra isso.
- Toda decisão fica gravada e não pode ser alterada nem apagada.
- A Carteira lista o que está **aguardando aprovação**.
- `exigir_aprovado` é o trava que qualquer exportação ou envio deve chamar antes de sair.

## O que cada workflow faz e entrega (`api.etapas`)
| Workflow | Etapa 2 | O contador decide | A aprovação produz |
| --- | --- | --- | --- |
| Simulação | análise do cliente no semestre pedido | se o resultado serve | parecer "Impacto da reforma tributária", válido até o fim do semestre |
| Revisão das notas | itens com CST, cClassTrib ou NCM com problema | item a item, corrigir ou manter | parecer da revisão e tarefa de correção |
| Plano de ação | tarefas e comunicado propostos | quais tarefas ficam e o texto do comunicado | tarefas abertas e orientação registrada |

Tudo é produzido na mesma transação da aprovação. Mudar uma **resposta** desfaz as etapas já concluídas, porque o
cálculo usou a resposta antiga. Desfazer a aprovação marca o parecer como "revisar". O app não envia nada ao cliente.

## Fora do escopo
- O **conteúdo** da etapa 2 da conferência de CBS e IBS (#56), que espera o leiaute oficial da apuração
  assistida. Até lá a etapa mostra "Esta etapa entra com a tarefa #56".
- Fila externa (Celery, Redis): fora do escopo do #100.
- Exportar ou enviar o resultado.

## Regras fiscais envolvidas
Nenhuma é escrita aqui. As etapas registram, em `regras`, a regra, a chave e a versão da tabela que usaram.

## Como testar
- `services/banco/tests/test_workflows.py`: catálogo, retomada, descoberta, validação, tarefa durável,
  falha, aprovação (só o contador), devolução, desfazer, invalidação por premissa, isolamento entre
  escritórios, decisões imutáveis.
- `services/api/tests/test_workflows.py`: o mesmo pelo HTTP, com login, papéis e 404 entre escritórios.
- `apps/web/src/paginas/Workflows.test.tsx`: as duas páginas e a seção da Carteira.

## Pronto quando
- [x] Critérios da issue cumpridos, exceto o conteúdo das etapas citado acima
- [x] Testes, lint e tipos passam
- [x] Nenhum dado de cliente no repositório
