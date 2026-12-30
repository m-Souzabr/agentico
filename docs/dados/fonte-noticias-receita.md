# Fonte do hub de notícias: Receita Federal (issue #68)

Testado ao vivo em **30/12/2026**.

## Resultado
| Teste | Resultado |
| --- | --- |
| [RSS](https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/reforma-tributaria-do-consumo/ultimas-noticias/noticias/RSS) | **HTTP 200**, 18 KB, 15 itens de 11/12 a 29/12/2026 |
| [Listagem da página](https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/reforma-tributaria-do-consumo/ultimas-noticias) | **HTTP 200**, 280 KB, 30 notícias no HTML (alternativa se o RSS falhar) |
| `robots.txt` do gov.br | sem regra bloqueando esta seção |
| Licença | página oficial: "Todo o conteúdo deste site está publicado sob a licença **Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada**" (CC BY-ND 3.0) |

## Como ler o feed
- O servidor anuncia `application/atom+xml`, mas o conteúdo é **RSS 1.0 (RDF)**: raiz `rdf:RDF`, itens em `http://purl.org/rss/1.0/`, datas em `dc:date`. Um leitor deve ler o formato real, não o cabeçalho.
- Campos por item: `title`, `link`, `description` (resumo), `date` (UTC), `subject` (ex.: `RTC`), `type`. Os campos `creator`, `rights` e `publisher` vêm **vazios**: a atribuição precisa ser escrita pelo app ("Fonte: Receita Federal").
- O feed traz só os 15 itens mais recentes: o app precisa guardar o que já viu para manter histórico.
- Use um `User-Agent` identificável e leitura espaçada (ex.: a cada 30 minutos).

## Condições de uso (CC BY-ND 3.0) e o que isso exige do app
- **Atribuição:** sempre mostrar a Receita Federal como fonte e o link da notícia original.
- **Sem derivações:** não publicar versão adaptada ou resumida *no lugar* do texto original. O app deve exibir título, resumo e link **como publicados**. Texto produzido pela IA (ex.: "quais clientes são afetados", #67) deve aparecer **separado e identificado como comentário do app**, nunca reescrevendo a notícia.
- Uso interno do escritório para análise é compatível; republicar fora do escritório exigiria nova conferência.
- Esta é uma leitura prática do texto da licença, não parecer jurídico; vale a conferência de Marcio antes da liberação (#39).

## Para a página Notícias (#66)
O leitor deve tolerar falha do RSS (usar a listagem), guardar a data da última leitura e nunca bloquear a página por falha da fonte.
