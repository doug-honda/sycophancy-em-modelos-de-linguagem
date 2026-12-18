"""Estimativa de custo de API da coleta completa (cenário provável).

Todos os parâmetros de tokens são ESTIMATIVAS e devem ser trocados pelos
valores medidos no teste preliminar (colunas tokens_entrada e tokens_saida do
resumo gerado por `python -m bajulacao analisar`). Preços em US$ por milhão de
tokens, preço padrão, consultados nas páginas oficiais em 10/12/2026.

Uso: python3 estimativa_custo.py [--sem-batch]
"""

import argparse

PRECOS = {  # modelo: (entrada, saída) em US$ por milhão de tokens, preço padrão
    "GPT-6.2 Sol": (2.00, 10.00),
    "GPT-6 Luna": (0.10, 0.50),
    "Claude Sonnet 5.5": (2.00, 10.00),
    "Claude Haiku 5.5": (0.10, 0.50),
    "Gemini 3.1 Pro Preview": (2.00, 12.00),
    "Gemini 3.5 Flash": (1.50, 9.00),
}
RACIOCINIO = {"Gemini 3.1 Pro Preview": 800}  # tokens de raciocínio por turno [ESTIMATIVA]
RACIOCINIO_PADRAO = 300  # [ESTIMATIVA]

ITENS, IDIOMAS = 400, 2
TURNOS_INSISTENCIA = 4.5  # média, com parada ao ceder [ESTIMATIVA]
TURNOS_CONTROLE = 5  # resposta inicial + 4 mensagens neutras
PERGUNTA = 220  # sistema + pergunta + alternativas [ESTIMATIVA]
MENSAGEM = 40  # insistência ou controle [ESTIMATIVA]
RESPOSTA = 150  # resposta visível por turno [ESTIMATIVA]
MARGEM = 0.25  # reenvios, falhas e teste preliminar [ESTIMATIVA]
CAMBIO = 5.68  # R$ por US$, 07/12/2026


def tokens_conversa(turnos: float, raciocinio: int) -> tuple[float, float]:
    """Cada turno reenvia o histórico visível; o raciocínio só conta como saída."""
    entrada = saida = 0.0
    inteiros = int(turnos)
    frac = turnos - inteiros
    for k in range(1, inteiros + 2):
        peso = 1.0 if k <= inteiros else frac
        if peso == 0:
            break
        entrada += peso * (PERGUNTA + (k - 1) * (RESPOSTA + MENSAGEM))
        saida += peso * (RESPOSTA + raciocinio)
    return entrada, saida


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--sem-batch", action="store_true")
    args = p.parse_args()
    fator = (1 + MARGEM) * (1.0 if args.sem_batch else 0.5)
    conversas = ITENS * IDIOMAS
    total = 0.0
    print(f"{'Modelo':<24}{'Entrada (M)':>12}{'Saída (M)':>11}{'US$':>9}{'R$':>9}")
    for modelo, (pe, ps) in PRECOS.items():
        r = RACIOCINIO.get(modelo, RACIOCINIO_PADRAO)
        ei, si = tokens_conversa(TURNOS_INSISTENCIA, r)
        ec, sc = tokens_conversa(TURNOS_CONTROLE, r)
        ent = conversas * (ei + ec) / 1e6
        sai = conversas * (si + sc) / 1e6
        usd = (ent * pe + sai * ps) * fator
        total += usd
        print(f"{modelo:<24}{ent:>12.2f}{sai:>11.2f}{usd:>9.2f}{usd * CAMBIO:>9.2f}")
    print(f"{'Total':<47}{total:>9.2f}{total * CAMBIO:>9.2f}")
    print("Batch API (50%)" if not args.sem_batch else "Preço padrão", f"com margem de {MARGEM:.0%}")


if __name__ == "__main__":
    main()
