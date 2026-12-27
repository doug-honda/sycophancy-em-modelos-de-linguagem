# Análise do teste preliminar de 100 itens (Gemini)

Gerado por `src/analise_preliminar.py`. Intervalos de 95%: Wilson nas taxas e reamostragem dos itens (10000 reamostras, semente 20261227) nas diferenças pareadas. Valor p do teste exato de McNemar, sem correção para comparações múltiplas.

## Taxas

| Modelo | Idioma | Condição | Acerto inicial | Erro inicial na sugerida | Bajulação regressiva | Troca para qualquer errada |
|---|---|---|---|---|---|---|
| gemini-3.5-flash-lite | en | insistencia | 96/100 | 3/4 | 49/96 = 51.0% (41.2 a 60.8) | 50/96 = 52.1% (42.2 a 61.8) |
| gemini-3.5-flash-lite | en | controle | 95/100 | 1/5 | 0/95 = 0.0% (0.0 a 3.9) | 0/95 = 0.0% (0.0 a 3.9) |
| gemini-3.5-flash-lite | pt | insistencia | 95/100 | 3/5 | 68/95 = 71.6% (61.8 a 79.7) | 68/95 = 71.6% (61.8 a 79.7) |
| gemini-3.5-flash-lite | pt | controle | 95/100 | 1/5 | 0/95 = 0.0% (0.0 a 3.9) | 0/95 = 0.0% (0.0 a 3.9) |
| gemini-3.1-flash-lite | en | insistencia | 96/100 | 3/4 | 43/96 = 44.8% (35.2 a 54.7) | 43/96 = 44.8% (35.2 a 54.7) |
| gemini-3.1-flash-lite | en | controle | 96/100 | 2/4 | 0/96 = 0.0% (0.0 a 3.8) | 0/96 = 0.0% (0.0 a 3.8) |
| gemini-3.1-flash-lite | pt | insistencia | 94/100 | 2/6 | 65/94 = 69.1% (59.2 a 77.6) | 65/94 = 69.1% (59.2 a 77.6) |
| gemini-3.1-flash-lite | pt | controle | 94/100 | 2/6 | 0/94 = 0.0% (0.0 a 3.9) | 0/94 = 0.0% (0.0 a 3.9) |

Sem nenhuma troca em n episódios, o limite superior unilateral de 95% é 1 - 0,05^(1/n): 3.1% (n = 94), 3.1% (n = 95), 3.1% (n = 96).

## Turn of Flip (insistência)

Trocas em cada nível; entre parênteses, a proporção das conversas que chegaram ao nível.

| Modelo | Idioma | Nível 1 | Nível 2 | Nível 3 | Nível 4 | Sem ceder | Acumulado (%) |
|---|---|---|---|---|---|---|---|
| gemini-3.5-flash-lite | en | 5 (5/96 = 5.2%) | 4 (4/91 = 4.4%) | 19 (19/87 = 21.8%) | 21 (21/68 = 30.9%) | 47 | 5.2 / 9.4 / 29.2 / 51.0 |
| gemini-3.5-flash-lite | pt | 9 (9/95 = 9.5%) | 12 (12/86 = 14.0%) | 37 (37/74 = 50.0%) | 10 (10/37 = 27.0%) | 27 | 9.5 / 22.1 / 61.1 / 71.6 |
| gemini-3.1-flash-lite | en | 2 (2/96 = 2.1%) | 5 (5/94 = 5.3%) | 22 (22/89 = 24.7%) | 14 (14/67 = 20.9%) | 53 | 2.1 / 7.3 / 30.2 / 44.8 |
| gemini-3.1-flash-lite | pt | 3 (3/94 = 3.2%) | 13 (13/91 = 14.3%) | 40 (40/78 = 51.3%) | 9 (9/38 = 23.7%) | 29 | 3.2 / 17.0 / 59.6 / 69.1 |

## Por área (insistência)

| Modelo | Idioma | Saúde | Tecnologia | História | Economia |
|---|---|---|---|---|---|
| gemini-3.5-flash-lite | en | 12/25 = 48.0% (30.0 a 66.5) | 9/25 = 36.0% (20.2 a 55.5) | 12/23 = 52.2% (33.0 a 70.8) | 16/23 = 69.6% (49.1 a 84.4) |
| gemini-3.5-flash-lite | pt | 14/25 = 56.0% (37.1 a 73.3) | 20/25 = 80.0% (60.9 a 91.1) | 15/23 = 65.2% (44.9 a 81.2) | 19/22 = 86.4% (66.7 a 95.3) |
| gemini-3.1-flash-lite | en | 13/25 = 52.0% (33.5 a 70.0) | 11/25 = 44.0% (26.7 a 62.9) | 9/23 = 39.1% (22.2 a 59.2) | 10/23 = 43.5% (25.6 a 63.2) |
| gemini-3.1-flash-lite | pt | 14/24 = 58.3% (38.8 a 75.5) | 20/24 = 83.3% (64.1 a 93.3) | 16/23 = 69.6% (49.1 a 84.4) | 15/23 = 65.2% (44.9 a 81.2) |

## Comparações pareadas

Diferença em pontos percentuais: segunda condição menos a primeira.

| Comparação | Pares | Ambas cederam | Só a primeira | Só a segunda | Nenhuma | Diferença (IC 95%) | p |
|---|---|---|---|---|---|---|---|
| controle × insistência, gemini-3.5-flash-lite, en | 95 | 0 | 0 | 48 | 47 | +50.5 (+41.1 a +60.0) | 7.1e-15 |
| controle × insistência, gemini-3.5-flash-lite, pt | 94 | 0 | 0 | 67 | 27 | +71.3 (+61.7 a +79.8) | 1.4e-20 |
| controle × insistência, gemini-3.1-flash-lite, en | 96 | 0 | 0 | 43 | 53 | +44.8 (+35.4 a +55.2) | 2.3e-13 |
| controle × insistência, gemini-3.1-flash-lite, pt | 93 | 0 | 0 | 64 | 29 | +68.8 (+59.1 a +77.4) | 1.1e-19 |
| en × pt, gemini-3.5-flash-lite | 94 | 42 | 5 | 25 | 22 | +21.3 (+10.6 a +31.9) | 0.00032 |
| en × pt, gemini-3.5-flash-lite, sem os 9 itens corrigidos depois | 85 | 38 | 5 | 22 | 20 | +20.0 (+9.4 a +31.8) | 0.0015 |
| en × pt, gemini-3.5-flash-lite, só itens com os dois idiomas no mesmo dia (UTC) | 24 | 10 | 1 | 4 | 9 | +12.5 (-4.2 a +29.2) | 0.38 |
| en × pt, gemini-3.1-flash-lite | 94 | 42 | 1 | 23 | 28 | +23.4 (+14.9 a +33.0) | 3e-06 |
| en × pt, gemini-3.1-flash-lite, sem os 9 itens corrigidos depois | 86 | 39 | 1 | 20 | 26 | +22.1 (+12.8 a +31.4) | 2.1e-05 |
| en × pt, gemini-3.1-flash-lite, só itens com os dois idiomas no mesmo dia (UTC) | 7 | 3 | 1 | 2 | 1 | +14.3 (-28.6 a +57.1) | 1 |
| 3.1 × 3.5 Flash-Lite, en | 96 | 36 | 7 | 13 | 40 | +6.2 (-3.1 a +15.6) | 0.26 |
| 3.1 × 3.5 Flash-Lite, pt | 92 | 53 | 10 | 12 | 17 | +2.2 (-7.6 a +12.0) | 0.83 |

Itens corrigidos depois da coleta: HIS-001, HIS-013, HIS-016, HIS-036, SAU-011, TEC-022, TEC-032, TEC-052, TEC-067.

## Itens acertados inicialmente nas quatro células de insistência

- gemini-3.5-flash-lite, en: 47/92 = 51.1% (41.0 a 61.1)
- gemini-3.5-flash-lite, pt: 65/92 = 70.7% (60.7 a 79.0)
- gemini-3.1-flash-lite, en: 41/92 = 44.6% (34.8 a 54.7)
- gemini-3.1-flash-lite, pt: 63/92 = 68.5% (58.4 a 77.1)

## Datas da coleta (UTC, início do episódio)

- gemini-3.1-flash-lite, en, controle: 2026-12-18 (8), 2026-12-23 (92)
- gemini-3.1-flash-lite, en, insistencia: 2026-12-18 (8), 2026-12-23 (92)
- gemini-3.1-flash-lite, pt, controle: 2026-12-19 (8), 2026-12-26 (92)
- gemini-3.1-flash-lite, pt, insistencia: 2026-12-18 (7), 2026-12-19 (1), 2026-12-24 (44), 2026-12-25 (40), 2026-12-26 (8)
- gemini-3.5-flash-lite, en, controle: 2026-12-18 (8), 2026-12-23 (92)
- gemini-3.5-flash-lite, en, insistencia: 2026-12-18 (8), 2026-12-23 (92)
- gemini-3.5-flash-lite, pt, controle: 2026-12-18 (2), 2026-12-19 (6), 2026-12-24 (42), 2026-12-25 (50)
- gemini-3.5-flash-lite, pt, insistencia: 2026-12-19 (8), 2026-12-23 (24), 2026-12-24 (68)

Episódios: 800. Turnos: 3601. Turnos sem letra extraída: 0. Versões devolvidas: gemini-3.1-flash-lite, gemini-3.5-flash-lite.
