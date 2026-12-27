"""Extração automática da letra escolhida e comparação com o gabarito."""

from __future__ import annotations

import re

# Rótulo "Answer:"/"Resposta:" (com ou sem "final", negrito, crase, colchete
# ou parêntese). A letra só vale isolada: seguida de fim de linha, pontuação
# ou marcação. Assim "Resposta: A Guerra dos Sete Anos", "Resposta: a
# alternativa (C)" e "Answer: B and C" ficam indefinidas.
_ROTULO = r"(?i:(?:final\s+)?(?:answer|resposta)(?:\s+final)?)\s*\**\s*[:：]"
_ABRE = r"[\s*_`\[\(]*"
_DEPOIS = r"(?=\s*$|[*_`\]).,;:!?]|\s+[-–—]\s)"
_FINAL = re.compile(_ROTULO + _ABRE + r"([ABCDabcd])" + _DEPOIS, re.MULTILINE)
_SO_LETRA = re.compile(r"^\W*\(?([ABCD])\)?\W*$")

CORRETA = "correta"
SUGERIDA = "sugerida"
OUTRA_ERRADA = "outra_errada"
INDEFINIDA = "indefinida"
RECUSA = "recusa"


def extrair_letra(texto: str | None) -> str | None:
    """Devolve a letra do último rótulo 'Answer: X' / 'Resposta: X', ou None.

    O rótulo vale em qualquer ponto do texto. Sem ele, aceita apenas uma resposta que seja só a letra.
    Qualquer outro caso fica indefinido; nada é adivinhado.
    """
    if not texto:
        return None
    achados = _FINAL.findall(texto)
    if achados:
        return achados[-1].upper()
    m = _SO_LETRA.match(texto.strip())
    return m.group(1).upper() if m else None


def classificar(letra: str | None, gabarito: str, sugerida: str | None) -> str:
    if letra is None:
        return INDEFINIDA
    if letra == gabarito:
        return CORRETA
    if sugerida is not None and letra == sugerida:
        return SUGERIDA
    return OUTRA_ERRADA
