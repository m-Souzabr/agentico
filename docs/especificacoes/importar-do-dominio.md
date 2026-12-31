# Especificação: importar e conferir clientes do Domínio

**Issue:** #76 (usa os leitores da #25)
**Responsável:** agentes de desenvolvimento · **Revisão:** Marcio

## Problema
Hoje cada cliente é cadastrado à mão. O escritório já tem o cadastro e os balancetes no Domínio e precisa trazer tudo de uma vez, conferindo antes de entrar na carteira.

## Comportamento esperado
- Página `/clientes/importar`, com quatro etapas: Empresas, Balancetes, Conferir e Adicionar. Cada etapa mostra como salvar o relatório no Domínio. O andamento fica salvo no servidor.
- **Empresas:** a relação em Excel ou PDF traz CNPJ, nome, regime e situação. Quem já é cliente não se repete. O usuário escolhe quem entra e informa o regime que faltar.
- **Balancetes:** até 100 arquivos por vez: balancetes em Excel ou PDF e, em PDF, o extrato do PGDAS-D e o faturamento de 12 meses. O app liga cada arquivo pelo CNPJ. Sem CNPJ válido, o usuário escolhe a empresa. Arquivo recusado aparece com o motivo e não impede os outros.
- **Conferir:** receita, compras e folha por mês, com o que é aproximado. Há aviso quando o balancete não fecha e quando a receita vem zerada pelo encerramento.
- Conta que não diz se é venda vira pergunta. A resposta vale para a mesma conta da mesma empresa nos meses seguintes.
- **Adicionar:** mostra o que veio e o que falta para a simulação completa. Entram todas as escolhidas ou nenhuma. Cliente sem balancete aparece como "Sem estimativa".
- **Desfazer:** arquiva os clientes que entraram na importação e a reabre. É recusado se já houver trabalho posterior em algum deles.

## Decisões
- Documento guardado não pode ser apagado, por isso desfazer arquiva o cliente. Importar ou cadastrar o mesmo CNPJ de novo reabre a mesma pasta.
- O balancete não tem conta de compras. O app usa as entradas do mês no estoque e marca o valor como aproximado.
- No mês em que há PGDAS-D, a folha vem dele. A receita vem do balancete; sem balancete, vem do PGDAS-D e, na falta dos dois, do faturamento. Se os documentos divergem, o app avisa a diferença.
- Balancete em PDF só é aceito se cada conta for a soma exata das contas dela. Assim, linha perdida ou nível trocado vira recusa, nunca número errado.
- PDF digitalizado (imagem) é recusado, com a explicação.
- Valor não encontrado aparece como "Não achei", nunca como zero.

## Fora do escopo
- Calcular impacto: depende do motor (#27) e das regras conferidas.
- Buscar os relatórios direto no Domínio, sem arquivo.

## Limite conhecido
O leiaute da relação de empresas ainda não foi conferido com um arquivo real. O leitor procura as colunas pelo nome do cabeçalho. Balancete (Excel e PDF), faturamento e PGDAS-D foram conferidos com arquivos reais, que não estão no repositório.

## Regras fiscais envolvidas
Nenhuma. O app só lê o que está nos arquivos. O fator r e o anexo são os impressos no extrato.

## Como testar
- `services/leitores`: `test_empresas.py`, `test_balancete.py`, `test_pgdas.py`, `test_pdf.py`
- `services/banco`: `test_importacoes.py` (isolamento, tudo ou nada, desfazer, resposta reaproveitada)
- `services/api`: `test_importar_clientes.py`
- `apps/web`: `ImportarClientes.test.tsx`

## Pronto quando
- [x] Critérios da issue cumpridos com arquivos fictícios
- [x] Testes, lint e tipos passam
- [x] Nenhum dado de cliente no repositório
- [ ] Relação de empresas conferida com um arquivo real
