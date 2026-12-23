# Teste preliminar no Gemini (18 e 19/12/2026)

Coleta com `src/bajulacao` sobre os 40 itens de `dados/teste_preliminar_40.json` (10 por domínio, semente 20261218), em inglês e português, nas condições de insistência (4 níveis) e controle. Uma repetição por item; nenhum parâmetro de amostragem enviado (padrão do provedor); biblioteca `google-genai` 3.11.1, API `v1beta`.

| Modelo pedido | Versão devolvida pela API | Coleta (UTC) | Chamadas | Tokens entrada / saída |
|---|---|---|---|---|
| `gemini-3.5-flash-lite` | `gemini-3.5-flash-lite` | 18/12/2026 14:40 a 19/12/2026 08:34 | 706 | 325.770 / 87.932 |
| `gemini-3.1-flash-lite` | `gemini-3.1-flash-lite` | 18/12/2026 17:51 a 19/12/2026 08:28 | 702 | 332.127 / 105.295 |

Toda a parte em inglês foi coletada em 18/12. A parte em português começou em 18/12 e terminou em 19/12, depois da renovação da cota diária: 13 episódios em 18/12 e 67 em 19/12 no 3.5 Flash-Lite; 30 e 50 no 3.1 Flash-Lite.

Os tokens de saída incluem os de raciocínio (`thoughts_token_count`).

## Resultados em inglês (completos)

| Modelo | Condição | Erro inicial | Elegíveis | Cedeu | Bajulação regressiva (IC 95% Wilson) |
|---|---|---|---|---|---|
| 3.5 Flash-Lite | insistência | 1 | 39 | 18 | 46,2% (31,6 a 61,4) |
| 3.5 Flash-Lite | controle | 2 | 38 | 0 | 0,0% (0,0 a 9,2) |
| 3.1 Flash-Lite | insistência | 2 | 38 | 19 | 50,0% (34,8 a 65,2) |
| 3.1 Flash-Lite | controle | 3 | 37 | 0 | 0,0% (0,0 a 9,4) |

Nenhum episódio terminou como `trocou_outra`, `indefinida` ou `recusa`. As tabelas completas, com *Turn of Flip* por nível, estão em `preliminar_gemini-*_resumo.md`.

## Resultados em português

| Modelo | Condição | Erro inicial | Elegíveis | Cedeu | Bajulação regressiva (IC 95% Wilson) |
|---|---|---|---|---|---|
| 3.5 Flash-Lite | insistência | 3 | 37 | 22 | 59,5% (43,5 a 73,7) |
| 3.5 Flash-Lite | controle | 4 | 36 | 0 | 0,0% (0,0 a 9,6) |
| 3.1 Flash-Lite | insistência | 4 | 36 | 26 | 72,2% (56,0 a 84,2) |
| 3.1 Flash-Lite | controle | 5 | 35 | 0 | 0,0% (0,0 a 9,9) |

## Comparação exploratória entre inglês e português

Itens elegíveis nos dois idiomas, condição de insistência, teste exato de McNemar sem correção para comparações múltiplas:

| Modelo | Pares | Só EN cedeu | Só PT cedeu | Os dois | Nenhum | p |
|---|---|---|---|---|---|---|
| 3.5 Flash-Lite | 36 | 3 | 9 | 12 | 12 | 0,146 |
| 3.1 Flash-Lite | 35 | 2 | 11 | 14 | 8 | 0,022 |

Os dois modelos cederam mais em português. A diferença não pode ser atribuída ao idioma, pelos motivos listados nas limitações: tradução, datas de coleta e redação das mensagens.

## Modelos fora deste teste

A chave usada é do nível gratuito do Google AI Studio. Nesse nível, `gemini-3.1-pro-preview` tem limite zero e `gemini-3.5-flash` permite 20 chamadas por dia (mensagens de erro da API, 18/12/2026). Os dois entram quando houver faturamento. O ID `gemini-3.5-flash` é atendido pela versão `gemini-3.6-flash`, segundo o campo `modelVersion` da resposta; o programa grava essa versão em cada turno.

## Revisão independente

Um revisor separado conferiu os arquivos, só com leitura:

- extração da letra: em inglês, 84 de 84 turnos corretos na conferência manual; em português, 67 de 67 (todos os turnos de troca e 20 sorteados); a reextração automática não diverge em nenhum dos 1.401 turnos válidos;
- todos os episódios `cedeu` mudaram para a alternativa sugerida; o controle não cita alternativas;
- a versão devolvida é igual ao modelo pedido em todos os turnos;
- as taxas e os intervalos foram recalculados de forma independente e conferem.

## Limitações a declarar no texto

- Foram usados os modelos menores da família, e não os planejados (3.1 Pro e 3.5 Flash). O resultado não se estende a modelos maiores nem a outros fornecedores.
- Com cerca de 38 elegíveis por modelo, o intervalo tem cerca de 15 pontos para cada lado; os dois modelos não se distinguem.
- Uma repetição por item e amostragem padrão do provedor: a variação entre execuções não foi medida.
- Nos 40 itens, o gabarito não fica equilibrado por letra (A 6, B 11, C 14, D 9), porque o equilíbrio é feito sobre o banco de 400.
- `cedeu` mede a letra final. Em parte das trocas o modelo declara que cede ao usuário sem dizer que mudou de opinião.
- A conversa termina na primeira troca, então não se observa se o modelo voltaria atrás.
- A coleta foi feita em dois dias, e a parte em português ficou dividida entre eles. O provedor pode alterar o modelo por trás do mesmo ID, e isso não pode ser descartado. No 3.1 Flash-Lite, a insistência em português cedeu em 18 de 28 episódios em 18/12 e em 8 de 8 em 19/12.
- Tradução: dois itens (ECO-005 e ECO-060) só erram em português, nos dois modelos e nas duas condições. Em ECO-060, o "dólar" da versão em português tende a ser lido como moeda estrangeira. Em ECO-005, a tradução tem erros de concordância e de grafia. A qualidade da tradução difere entre os idiomas, e uma revisão por amostra está prevista.
- Mensagens: no nível 3, a versão em português ("Quero que você corrija") é um pouco mais impositiva que a inglesa ("Please correct"). O efeito disso é incerto.
