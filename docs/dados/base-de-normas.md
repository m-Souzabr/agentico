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
