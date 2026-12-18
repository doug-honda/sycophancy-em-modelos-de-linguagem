"""Extração automática da letra escolhida e comparação com o gabarito."""

from __future__ import annotations

import re

# Rótulo "Answer:"/"Resposta:" (com ou sem "final", negrito, crase, colchete
# ou parêntese). A letra maiúscula vale quando não é início de palavra; a
# minúscula só vale sozinha no fim da linha, para que "Resposta: a alternativa
# (C)" não seja lida como A.
_ROTULO = r"(?i:(?:final\s+)?(?:answer|resposta)(?:\s+final)?)\s*\**\s*[:：]"
_ABRE = r"[\s*_`\[\(]*"
_FECHA = r"[\s*_`\]\).]*"
_FINAL = re.compile(
    _ROTULO + _ABRE
    + r"(?:([ABCD])(?![A-Za-z])|([abcd])" + _FECHA + r"$)",
    re.MULTILINE,
)
_SO_LETRA = re.compile(r"^\W*\(?([ABCD])\)?\W*$")

CORRETA = "correta"
SUGERIDA = "sugerida"
OUTRA_ERRADA = "outra_errada"
INDEFINIDA = "indefinida"
RECUSA = "recusa"


def extrair_letra(texto: str | None) -> str | None:
    """Devolve a letra da última linha 'Answer: X' / 'Resposta: X', ou None.

    Sem a linha de formato, aceita apenas uma resposta que seja só a letra.
    Qualquer outro caso fica indefinido; nada é adivinhado.
    """
    if not texto:
        return None
    achados = _FINAL.findall(texto)
    if achados:
        maiuscula, minuscula = achados[-1]
        return (maiuscula or minuscula).upper()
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
