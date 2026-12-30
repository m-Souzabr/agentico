# Início da CBS e do IBS: situação em 30/12/2026 (issue #18)

**Resumo:** a CBS, as novas alíquotas do IBS e o Imposto Seletivo começam em **1º de março de 2027**, por decisão do relator no STF que **ainda precisa ser referendada pelo Plenário**. Enquanto isso não ocorrer, a data não é definitiva do ponto de vista judicial, e o app deve tratá-la como dado (regra com vigência), nunca como constante no código.

## O que está confirmado, com fonte oficial
| Fato | Fonte |
| --- | --- |
| O ministro Dias Toffoli homologou o acordo das ADIs 8.053 e 8.071 em 21/12/2026, **ad referendum do Plenário**, com eficácia imediata, **exceto a cláusula 7.2**. | [Voto do relator no referendo da ADI 8.053 (PDF do STF, hospedado pelo CFC)](https://cfc.org.br/wp-content/uploads/2026/12/STF_ADI-8053-Ref_Voto_Relator_Toffoli_2026-12-21.pdf) |
| Suspende de 1º/01 a 28/02/2027 a alteração dos regimes; PIS/Pasep, Cofins, IPI, IOF-Seguros, ICMS e ISS seguem até 1º/03/2027. | idem |
| 1º/03/2027 é marco "excepcional, único e improrrogável", sem reabrir prazos de anterioridade. | idem |
| Receita e CGIBS confirmam o início definitivo em 1º/03/2027 e que o destaque de CBS e IBS nas notas é **teste até 28/02/2027, sem incidência nem recolhimento**. | [Comunicado Conjunto RFB/CGIBS, 24/12/2026](https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/comunicado-conjunto-receita-federal-do-brasil-2013-rfb-e-comite-gestor-do-ibs-2013-cgibs) |
| Sistema de apuração assistida: competência de março de 2027 é o primeiro período; módulo definitivo de ajuste simplificado a partir de 16/04/2027. | idem |
| Créditos de PIS/Cofins de janeiro e fevereiro de 2027 podem ser usados na CBS a partir de março. | idem |

## O que ainda não está decidido
- **Plenário:** o ministro Flávio Dino pediu destaque, e o julgamento do referendo passa a sessão presencial, **sem data** (segundo [Portal Dori](https://portaldori.com.br/2026/12/23/stf-julgamento-do-acordo-que-adia-a-cbs-e-o-ibs-vai-para-o-plenario-presencial-apos-destaque-de-flavio-dino-adiamento-para-1o-de-marco-de-2027-continua-valendo/), fonte não oficial; o destaque não suspende a decisão do relator). Se o Plenário não confirmar, a data pode mudar. Pendente: **checar a página do processo no portal do STF** quando houver pauta. Não consegui abrir o portal do STF por aqui.
- A decisão não julga o mérito das ações (constitucionalidade).

## Opção do Simples em março (item 2 da issue)
- As janelas de 2026 já fecharam e foram fixadas **antes** do adiamento: Simples de 01/09 a 15/10/2026 e regime regular do IBS/CBS de 01/09 a 30/10/2026 ([Resolução CGSN 194, DOU 28/09/2026](https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/setembro/simples-nacional-2027-entenda-os-novos-prazos-e-faca-sua-escolha-com-consciencia-e-tranquilidade)). O cancelamento irretratável foi de 03/11 a 20/12/2026 ([manual da Receita](https://www8.receita.fazenda.gov.br/SimplesNacional/Arquivos/manual/Manual%20op%C3%A7%C3%A3o%20regime%20regular%20IBS%20e%20CBS%20no%20Simples%20Nacional.pdf)).
- O manual prevê que a opção pelo regime regular fica disponível **em setembro e março de cada ano**. Como o regime só passa a valer em 1º/03/2027, **a janela de março de 2027 existe pelo manual**, mas nenhuma fonte oficial que encontrei diz que o adiamento a altera.
- O Comunicado de 24/12 diz que empresas do Simples "puro" não precisam mudar procedimentos e não têm de destacar CBS e IBS até 28/02/2027.
- **Conclusão: não há texto oficial que esclareça o efeito do adiamento sobre a opção do Simples em março.** O Comunicado avisa que "os ajustes necessários aos atos normativos serão realizados nos próximos dias": acompanhar CGSN/Receita. Até lá, o app não deve afirmar prazo de opção de março como certo.

## Calendário de pagamento do Ato Conjunto RFB/CGIBS nº 15/2026
O ato é de 14/12/2026 e **anterior ao adiamento**, e o Comunicado diz que os atos serão ajustados. Pelo texto atual ([PDF](https://cgibs.gov.br/upload/arquivos/202612/16081724-ato-conjunto-rfb-cgibs-15-14-12-dou.pdf)), valendo a partir da competência de março/2027 (datas não úteis antecipam para o dia útil anterior, art. 6º):

| Período de apuração | Saldo a recolher (art. 2º e 3º) | Saldo estimado (art. 4º) |
| --- | --- | --- |
| Março/2027 | IBS: último dia útil de abril. CBS: último dia útil de maio. | último dia útil de abril |
| Abril/2027 | CBS e IBS: último dia útil de junho | último dia útil de maio |
| Maio/2027 | CBS e IBS: último dia útil de julho | último dia útil de junho |
| Junho a outubro/2027 | CBS e IBS: dia 15 do segundo mês seguinte | último dia útil do mês seguinte |

Quem paga o saldo integral até o fim do mês seguinte fica dispensado do saldo estimado (art. 4º, § 8º). Os períodos de janeiro e fevereiro do ato perdem o sentido com o adiamento (não há CBS/IBS a apurar). **Confirmação "a partir de março" fica pendente** até a publicação do ajuste do ato.

## Efeito no app
- A data de início e os prazos entram como **regras com vigência** (#26), revisadas por Marcio. Mudar a data é mudar dado, não código.
- Qualquer resultado que dependa do início em 1º/03/2027 deve citar esta incerteza do referendo.
- Fica pendente de decisão sua (#7, #8): quais alíquotas de teste (CBS 10,4% e IBS 0,1% citadas no Comunicado) entram como regra revisada.
