# Leitura de XML de NF-e e SPED (#49)

Pesquisa feita em 30/12/2026 para a tarefa #49. O pacote está em `services/leitores`.
Nenhum arquivo de cliente entrou aqui: os testes geram arquivos fictícios em código.

## O que é lido

**NF-e e NFC-e (XML, modelos 55 e 65).** Por item: NCM, CFOP, valor, desconto, CST do ICMS (ou CSOSN),
CST do PIS e da COFINS e, quando existe, o grupo da reforma `det/imposto/IBSCBS`: CST, `cClassTrib`,
base, IBS e CBS. Totais do documento (`ICMSTot`, `IBSCBSTot`) são conferidos com a soma dos itens
(produtos, desconto, IBS, CBS); diferença é apontada, nunca corrigida. A situação vem do protocolo
(`autorizada` só com cStat 100 ou 150).

**EFD ICMS/IPI (SPED Fiscal).** Registros 0000, 0200 (NCM do item), C100 (documento) e C170 (itens: CFOP,
CST do ICMS, PIS e COFINS), mais a conferência do bloco 9 (9900 e 9999). A soma dos C170 é comparada com
`VL_MERC` **só** na condição que o guia manda: modelo diferente de 55, emissão de terceiros e situação 00 ou 01.

**Lote.** `ler_arquivos` aceita XML, SPED e ZIP (um nível), aponta arquivo inválido com o motivo, e aponta
duplicado (mesma chave de nota, ou mesmo CNPJ e período de SPED), dizendo se o conteúdo é idêntico ou não.

## Segurança

XML é dado não confiável: DTD, entidades e referências externas são recusados (biblioteca `defusedxml`).
ZIP tem limite de quantidade de arquivos e de tamanho descompactado, não abre ZIP dentro de ZIP, e os
nomes dos arquivos só servem de rótulo (nada é gravado em disco a partir deles).

## Fontes dos leiautes

- Guia Prático EFD-ICMS/IPI versão 3.1.8 (31/10/2024): posições de 0000, 0200, C100, C170, 9900, 9999.
- NT 2026.001 v1.0, leiaute 021 (vale de 01/01/2027 a 31/12/2027): **conferi que as posições lidas não mudaram**.
  Mudou o tipo do CNPJ e da chave de documento (de numérico para texto, por causa do CNPJ alfanumérico);
  o leitor aceita os dois.
- NT 2025.002-RTC v1.61 (NF-e): grupo `IBSCBS` (UB12 a UB15), `cClassTrib` (UB14), totais `IBSCBSTot` (W34 a W56).

## Premissa não confirmada

A chave de acesso da NF-e com CNPJ alfanumérico: a NT 2025.002 ainda descreve `chNFe` como numérico.
O leitor aceita letras no trecho do CNPJ e calcula o dígito verificador pelo valor ASCII menos 48
(igual ao cálculo numérico quando só há dígitos). **Confirmar com o MOC vigente antes de contar com isso.**

## O que NÃO foi feito

- **Apuração assistida (item do #49).** Não há leiaute oficial verificável hoje:
  - CBS: a Receita oferece download em JSON pela API (`api.receitafederal.gov.br/rtc/download/v1/{tiquete}`,
    com credencial gerada no Portal Nacional da Tributação sobre o Consumo, duas consultas por CNPJ por dia,
    arquivo disponível por 24 horas). O Manual da Plataforma da CBS (21/05/2026) **não traz os campos do JSON**.
    O Swagger que ele cita é o da Calculadora de Tributos, não o do download da apuração.
  - IBS: o Comitê Gestor ainda não publicou o leiaute do arquivo (cartilha de janeiro de 2026; pode estar defasada).
  - Escrever um leitor agora seria inventar o formato. Fica para quando o leiaute for obtido (pode vir do
    contador, que baixa o arquivo pelo portal e envia um exemplo anonimizado).
- **EFD-Contribuições** (PIS/COFINS): outro leiaute; o arquivo é recusado com mensagem, não interpretado.
- **Gravação no banco** das notas e itens lidos, e o envio pela tela: próxima etapa.
- Não foi testado com arquivos reais de contribuintes, só com arquivos fictícios montados a partir dos guias.

## Gravação das notas no banco (#49)

- `nota_fiscal` e `nota_item` (migração 0008): uma nota por cliente e chave de acesso, com RLS por escritório e cliente. São dado de origem: o app só tem SELECT e INSERT, e um gatilho barra UPDATE e DELETE até para o dono da tabela.
- A nota só entra se o CNPJ do cliente for o emitente ou o destinatário. O SPED só entra se o CNPJ do 0000 for o do cliente. Cliente sem CNPJ cadastrado não importa nada.
- O XML original vai para a pasta do cliente (documento com hash), na competência da emissão. Reenviar o mesmo arquivo não duplica.
- Nota com totais que não conferem é gravada com o aviso (divergências), não é descartada: o contador decide.
- Endpoint `POST /clientes/{id}/importacao` (até 200 arquivos, 300 MB) e `GET /clientes/{id}/notas`.
- **Ainda não gravado:** os itens e documentos do SPED. Hoje o SPED é conferido e guardado como arquivo; a tabela de itens do SPED fica para quando houver o cruzamento com as notas.
- Testado só com arquivos fictícios.
