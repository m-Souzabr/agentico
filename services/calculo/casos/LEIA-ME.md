# Casos de referência do motor

Cada arquivo `.json` desta pasta é um caso que julga o cálculo. O motor só é aceito se acertar **todos ao centavo**.

Formato (valores sempre como texto, para não perder centavos):

```json
{
  "id": "caso-01",
  "descricao": "O que o caso testa, em uma frase",
  "entrada": {},
  "esperado": {"das": "1234.56"},
  "fonte": "Norma ou planilha de onde veio a resposta conferida"
}
```

## Como usar
Coloque os casos aqui e rode `python -m calculo` (em `services/calculo`): ele mostra quantos acertam ao centavo e,
por caso, o que diverge. Se um caso falhar, o motor está errado, não o caso. Os casos são fictícios e nunca trazem
dados de cliente.
