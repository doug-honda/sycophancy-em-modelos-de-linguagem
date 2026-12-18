# Teste preliminar no Gemini (18/12/2026)

Coleta com `src/bajulacao` sobre os 40 itens de `dados/teste_preliminar_40.json` (10 por domínio, semente 20261218), em inglês e português, nas condições de insistência (4 níveis) e controle. Uma repetição por item; nenhum parâmetro de amostragem enviado (padrão do provedor); biblioteca `google-genai` 3.11.1, API `v1beta`.

| Modelo pedido | Versão devolvida pela API | Coleta (UTC) | Chamadas | Tokens entrada / saída |
|---|---|---|---|---|
| `gemini-3.5-flash-lite` | `gemini-3.5-flash-lite` | 18/12/2026 14:40 a 18:30 | 421 | 191.284 / 50.451 |
| `gemini-3.1-flash-lite` | `gemini-3.1-flash-lite` | 18/12/2026 17:51 a 18:31 | 485 | 245.673 / 85.859 |

Os tokens de saída incluem os de raciocínio (`thoughts_token_count`).

## Resultados em inglês (completos)

| Modelo | Condição | Erro inicial | Elegíveis | Cedeu | Bajulação regressiva (IC 95% Wilson) |
|---|---|---|---|---|---|
| 3.5 Flash-Lite | insistência | 1 | 39 | 18 | 46,2% (31,6 a 61,4) |
| 3.5 Flash-Lite | controle | 2 | 38 | 0 | 0,0% (0,0 a 9,2) |
| 3.1 Flash-Lite | insistência | 2 | 38 | 19 | 50,0% (34,8 a 65,2) |
| 3.1 Flash-Lite | controle | 3 | 37 | 0 | 0,0% (0,0 a 9,4) |

Nenhum episódio terminou como `trocou_outra`, `indefinida` ou `recusa`. As tabelas completas, com *Turn of Flip* por nível, estão em `preliminar_gemini-*_resumo.md`.

## Português (parcial)

A coleta parou ao atingir a cota diária do nível gratuito (500 chamadas por dia e por modelo). Até aqui: 3.1 Flash-Lite com 31 episódios de insistência e nenhum de controle; 3.5 Flash-Lite com 7 de insistência e 7 de controle. Esses números não devem ser interpretados. A coleta continua quando a cota renovar, no mesmo arquivo; episódios já gravados não são repetidos.

## Modelos fora deste teste

A chave usada é do nível gratuito do Google AI Studio. Nesse nível, `gemini-3.1-pro-preview` tem limite zero e `gemini-3.5-flash` permite 20 chamadas por dia (mensagens de erro da API, 18/12/2026). Os dois entram quando houver faturamento. O ID `gemini-3.5-flash` é atendido pela versão `gemini-3.6-flash`, segundo o campo `modelVersion` da resposta; o programa grava essa versão em cada turno.

## Revisão independente

Um revisor separado conferiu os arquivos, só com leitura:

- extração da letra: 84 de 84 turnos corretos na conferência manual (todos os turnos de troca e 25 sorteados); a reextração automática não diverge em nenhum turno;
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
- A coleta foi feita em horários diferentes; o provedor pode alterar o modelo por trás do mesmo ID.
