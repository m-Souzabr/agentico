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

## Quem pode mudar
Só Marcio. `TRAVA.sha256` guarda o hash de cada caso, e o teste `test_casos_protegidos.py` falha se um caso for
alterado, apagado ou acrescentado sem a trava. A trava e os casos têm Marcio como responsável em
`.github/CODEOWNERS`. Para atualizar a trava depois de uma mudança aprovada:

```bash
cd services/calculo && python -m calculo.casos --atualizar
```

Quem programa o motor não mexe nesta pasta: se um caso falhar, o motor está errado, não o caso.
Os casos são fictícios e nunca trazem dados de cliente.
