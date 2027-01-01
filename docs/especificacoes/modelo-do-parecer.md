# Modelo do parecer para o cliente

Documento em HTML que o escritório entrega ao cliente final depois da aprovação. Um arquivo só, com fonte e
estilo embutidos e sem script: abre em qualquer navegador, vai por e-mail e vira PDF em A4 pela impressão.

- `GET /api/pareceres/<id>/cliente`: na tela, com os botões de imprimir, baixar e ver com ou sem gráficos
- `?graficos=nao`: troca cada gráfico por uma tabela com os mesmos valores
- `?baixar=sim`: baixa o arquivo limpo, sem os botões

Rascunho não abre. Parecer vencido, substituído ou marcado para revisar abre com o aviso "Não entregar".

## Ordem do documento
Conclusão, `Projeções` em destaque, `Resultado` ("O que muda") com os gráficos, `Recomendações`, `Providências`, as demais
seções do parecer na ordem em que foram escritas e, no fim, `Premissas`, `Quando rever`, fontes e assinatura.
O modelo só reorganiza o texto aprovado: seção que ele não conhece aparece com o próprio título.

## Gráficos
Com dois a seis valores em reais em `Resultado`, a comparação em barras é automática (itens "Diferença" e
"Efeito" ficam fora das barras). Para outro gráfico, escreva uma seção `## Gráfico: título` depois daquela a que ele
pertence:

```markdown
## Gráfico: Receita e compras por mês

- Tipo: colunas
- Séries: Compras; Receita
- Jul: R$ 55.000,00; R$ 185.000,00
- Ago: R$ 58.000,00; R$ 192.000,00
- Nota: Só as compras geram crédito.
```

| Tipo | Para quê | Limites |
|---|---|---|
| `barras` | comparar valores; `Destaque: rótulo` deixa os outros em cinza | uma série |
| `colunas` | comparar períodos | até 4 séries |
| `linha` | evolução no tempo | até 4 séries |
| `composicao` | partes de um todo | até 6 partes, sem negativos |

Os valores de um gráfico têm todos a mesma unidade (R$, % ou número). Se algo não puder ser desenhado, sai a tabela, para
nenhum valor aprovado se perder.

## Identidade
As cores ficam no começo de `services/api/src/api/modelos/parecer.html`. A logo e o CRC são cadastrados no app, em
`/escritorio`: a logo (PNG ou JPEG, até 500 KB) pelo administrador ou contador responsável, e o CRC por cada contador
responsável, só o próprio. Sem logo, sai o nome do escritório. Sem CRC, sai o espaço para preencher e um aviso na tela: o registro
é obrigatório em todo trabalho do contador (Decreto-Lei 9.295/46, art. 20, parágrafo único).
