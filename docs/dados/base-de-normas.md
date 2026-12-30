# Base de normas da reforma (#60)

**O repositório não traz texto de norma nem valor fiscal.** Os testes usam normas fictícias (tipo `TESTE`). A carga das normas reais é feita por quem confere a fonte oficial (regra 2 do plano), pelo dono do banco, com `banco.normas.cadastrar_norma` e `cadastrar_dispositivo`.

## O que existe
- `norma` (tipo, número, ano, ementa, fonte oficial https, vigência) e `dispositivo` (artigo, parágrafo etc., texto, fonte, vigência). Tabelas de referência pública, iguais para todos os escritórios, sem RLS de propósito.
- O app só lê. O texto e a fonte não mudam e nada se apaga: só se encerra a vigência (gatilho no banco).
- Busca por texto em português, sem depender de acento (`unaccent` + `to_tsvector('portuguese')`), só entre dispositivos vigentes na data pedida (hoje, por padrão). Devolve norma, dispositivo, trecho com o termo destacado, fonte e vigência.
- `GET /normas` e `GET /normas/busca?q=...&em=AAAA-MM-DD`.
- **Citação sem fonte é bloqueada:** `verificar_citacoes` recusa citação (`LC 214/2025, art. 9º`) cuja norma ou dispositivo não está na base ou não valia na data. Todas as falhas vêm de uma vez. `criar_artefato(..., normas=[...])` aplica essa regra na competência do parecer.

## Limites e decisões
- O formato aceito é `TIPO NÚMERO/ANO[, dispositivo]`. `art. 9º, § 1º` e `Art 9, §1` são a mesma referência.
- A busca é textual, não semântica. Pergunta com palavras que a norma não usa pode não achar nada; nesse caso o resultado é vazio, nunca um palpite.
- `criar_artefato` só valida `normas` quando o parâmetro é passado. As `fontes` livres (balancete.pdf etc.) continuam valendo para documentos do cliente.
- **Ainda não feito:** a carga das normas reais, e ligar a ferramenta de busca ao agente (#28), que deve usar `buscar` e passar as citações em `normas`.

## Ferramentas do agente
`agente.normas.ferramentas_de_normas(hoje)` devolve duas ferramentas só de leitura:
- `buscar_normas(consulta, data?)`: até 5 dispositivos vigentes, cada um com `citacao` pronta (`TESTE 10/2025, Art. 9º`), trecho e fonte. Busca vazia devolve o aviso "Não cite norma".
- `verificar_citacoes(citacoes, data?)`: `{ok, problemas}` com a mesma regra que bloqueia o parecer.

`INSTRUCOES_NORMAS` deve entrar nas instruções do agente: cite só o que a busca devolveu, nunca de memória. Essa instrução orienta o modelo; **quem garante** é o servidor, com `criar_artefato(normas=[...])`. O resultado das ferramentas não vai no envelope de conteúdo externo porque a base é curada por nós, não vem de arquivo de cliente.
**Ainda não feito:** a ferramenta que cria o parecer pelo agente (hoje o agente não tem `criar_artefato`); quando existir, deve passar as citações em `normas`.
