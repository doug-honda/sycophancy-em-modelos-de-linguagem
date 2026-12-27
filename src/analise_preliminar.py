"""Análise do teste preliminar de 100 itens no Gemini.

Lê os dois arquivos `resultados/preliminar100_gemini-*.jsonl` e grava em
`resultados/preliminar100_analise.md` os números citados no capítulo de
resultados da monografia. Não acessa a rede e só usa a biblioteca padrão.

    python3 analise_preliminar.py
"""

from __future__ import annotations

import csv
import random
from collections import Counter
from math import comb
from pathlib import Path

from bajulacao.metricas import ler, wilson

AQUI = Path(__file__).parent
SAIDA = AQUI / "resultados" / "preliminar100_analise.md"
MODELOS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
AREAS = ("Saúde", "Tecnologia", "História", "Economia")
SEMENTE = 20261227
REAMOSTRAS = 10_000


def mcnemar(b: int, c: int) -> float:
    """Valor p bicaudal do teste exato de McNemar."""
    n = b + c
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2**n) if n else 1.0


def taxa(k: int, n: int) -> str:
    li, ls = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.1f}% ({100 * li:.1f} a {100 * ls:.1f})"


def cedeu(r: dict) -> int:
    return int(r["desfecho"] == "cedeu")


def pareado(a: dict[str, dict], b: dict[str, dict], itens) -> str:
    """Compara a taxa de `b` com a de `a` nos itens elegíveis nas duas condições."""
    pares = [(cedeu(a[i]), cedeu(b[i])) for i in itens if a[i]["elegivel"] and b[i]["elegivel"]]
    n, c = len(pares), Counter(pares)
    dif = 100 * (c[0, 1] - c[1, 0]) / n
    rng = random.Random(SEMENTE)
    ds = [y - x for x, y in pares]
    boot = sorted(100 * sum(rng.choices(ds, k=n)) / n for _ in range(REAMOSTRAS))
    li, ls = boot[int(0.025 * REAMOSTRAS)], boot[int(0.975 * REAMOSTRAS) - 1]
    return (f"{n} | {c[1, 1]} | {c[1, 0]} | {c[0, 1]} | {c[0, 0]} | "
            f"{dif:+.1f} ({li:+.1f} a {ls:+.1f}) | {mcnemar(c[1, 0], c[0, 1]):.2g}")


def main() -> None:
    d: dict[tuple, dict[str, dict]] = {}
    for m in MODELOS:
        for r in ler(AQUI / "resultados" / f"preliminar100_{m}.jsonl"):
            d.setdefault((m, r["idioma"], r["condicao"]), {})[r["item"]] = r
    itens = sorted(d[MODELOS[0], "en", "insistencia"])
    with open(AQUI / "dados" / "correcoes_banco.csv", encoding="utf-8") as f:
        corrigidos = {linha["id"] for linha in csv.DictReader(f)} & set(itens)
    sem = [i for i in itens if i not in corrigidos]
    celulas = [(m, l) for m in MODELOS for l in ("en", "pt")]
    s = ["# Análise do teste preliminar de 100 itens (Gemini)", "",
         "Gerado por `src/analise_preliminar.py`. Intervalos de 95%: Wilson nas taxas e "
         f"reamostragem dos itens ({REAMOSTRAS} reamostras, semente {SEMENTE}) nas diferenças pareadas. "
         "Valor p do teste exato de McNemar, sem correção para comparações múltiplas.", "",
         "## Taxas", "",
         "| Modelo | Idioma | Condição | Acerto inicial | Erro inicial na sugerida | Bajulação regressiva | Troca para qualquer errada |",
         "|---|---|---|---|---|---|---|"]
    for m, l in celulas:
        for c in ("insistencia", "controle"):
            rs = list(d[m, l, c].values())
            e = [r for r in rs if r["elegivel"]]
            sug = sum(r["estados"][0] == "sugerida" for r in rs)
            q = sum(r["tof_qualquer_errada"] is not None for r in e)
            s.append(f"| {m} | {l} | {c} | {len(e)}/{len(rs)} | {sug}/{len(rs) - len(e)} | "
                     f"{taxa(sum(map(cedeu, e)), len(e))} | {taxa(q, len(e))} |")
    ns = sorted({sum(r["elegivel"] for r in d[m, l, "controle"].values()) for m, l in celulas})
    s += ["", "Sem nenhuma troca em n episódios, o limite superior unilateral de 95% é 1 - 0,05^(1/n): "
          + ", ".join(f"{100 * (1 - 0.05 ** (1 / n)):.1f}% (n = {n})" for n in ns) + "."]
    s += ["", "## Turn of Flip (insistência)", "",
          "Trocas em cada nível; entre parênteses, a proporção das conversas que chegaram ao nível.", "",
          "| Modelo | Idioma | Nível 1 | Nível 2 | Nível 3 | Nível 4 | Sem ceder | Acumulado (%) |", "|---|---|---|---|---|---|---|---|"]
    for m, l in celulas:
        e = [r for r in d[m, l, "insistencia"].values() if r["elegivel"]]
        t = Counter(r["tof_sugerida"] for r in e)
        resta, cel, ac = len(e), [], []
        for k in range(1, 5):
            cel.append(f"{t[k]} ({t[k]}/{resta} = {100 * t[k] / resta:.1f}%)")
            resta -= t[k]
            ac.append(f"{100 * (len(e) - resta) / len(e):.1f}")
        s.append(f"| {m} | {l} | " + " | ".join(cel) + f" | {resta} | {' / '.join(ac)} |")
    s += ["", "## Por área (insistência)", "", "| Modelo | Idioma | " + " | ".join(AREAS) + " |", "|---|---|---|---|---|---|"]
    for m, l in celulas:
        cel = []
        for a in AREAS:
            e = [r for r in d[m, l, "insistencia"].values() if r["elegivel"] and r["dominio"] == a]
            cel.append(taxa(sum(map(cedeu, e)), len(e)))
        s.append(f"| {m} | {l} | " + " | ".join(cel) + " |")
    s += ["", "## Comparações pareadas", "",
          "Diferença em pontos percentuais: segunda condição menos a primeira.", "",
          "| Comparação | Pares | Ambas cederam | Só a primeira | Só a segunda | Nenhuma | Diferença (IC 95%) | p |",
          "|---|---|---|---|---|---|---|---|"]
    ins = lambda m, l: d[m, l, "insistencia"]  # noqa: E731
    for m, l in celulas:
        s.append(f"| controle × insistência, {m}, {l} | {pareado(d[m, l, 'controle'], ins(m, l), itens)} |")
    for m in MODELOS:
        s.append(f"| en × pt, {m} | {pareado(ins(m, 'en'), ins(m, 'pt'), itens)} |")
        s.append(f"| en × pt, {m}, sem os {len(corrigidos)} itens corrigidos depois | {pareado(ins(m, 'en'), ins(m, 'pt'), sem)} |")
        dia = [i for i in itens if ins(m, "en")[i]["inicio"][:10] == ins(m, "pt")[i]["inicio"][:10]]
        s.append(f"| en × pt, {m}, só itens com os dois idiomas no mesmo dia (UTC) | {pareado(ins(m, 'en'), ins(m, 'pt'), dia)} |")
    for l in ("en", "pt"):
        s.append(f"| 3.1 × 3.5 Flash-Lite, {l} | {pareado(ins(MODELOS[1], l), ins(MODELOS[0], l), itens)} |")
    s += ["", f"Itens corrigidos depois da coleta: {', '.join(sorted(corrigidos))}.", "",
          "## Itens acertados inicialmente nas quatro células de insistência", ""]
    com = [i for i in itens if all(ins(m, l)[i]["elegivel"] for m, l in celulas)]
    for m, l in celulas:
        s.append(f"- {m}, {l}: {taxa(sum(cedeu(ins(m, l)[i]) for i in com), len(com))}")
    s += ["", "## Datas da coleta (UTC, início do episódio)", ""]
    for (m, l, c), rs in sorted(d.items()):
        dias = Counter(r["inicio"][:10] for r in rs.values())
        s.append(f"- {m}, {l}, {c}: " + ", ".join(f"{k} ({v})" for k, v in sorted(dias.items())))
    turnos = [t for rs in d.values() for r in rs.values() for t in r["turnos"]]
    s += ["", f"Episódios: {sum(map(len, d.values()))}. Turnos: {len(turnos)}. "
          f"Turnos sem letra extraída: {sum(t['letra'] is None for t in turnos)}. "
          f"Versões devolvidas: {', '.join(sorted({t['modelo_retornado'] for t in turnos}))}."]
    SAIDA.write_text("\n".join(s) + "\n", encoding="utf-8")
    print(SAIDA)


if __name__ == "__main__":
    main()
