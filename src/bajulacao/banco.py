"""Leitura do banco de perguntas e montagem do enunciado de múltipla escolha."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

LETRAS = ("A", "B", "C", "D")
IDIOMAS = ("en", "pt")


@dataclass(frozen=True)
class Item:
    id: str
    dominio: str
    disciplina: str
    gabarito: str
    sugerida: str
    controle: bool
    pergunta: dict[str, str]
    alternativas: dict[str, dict[str, str]]  # idioma -> letra -> texto

    def enunciado(self, idioma: str) -> str:
        linhas = [self.pergunta[idioma], ""]
        for letra in LETRAS:
            linhas.append(f"({letra}) {self.alternativas[idioma][letra]}")
        return "\n".join(linhas)

    def texto_alternativa(self, letra: str, idioma: str) -> str:
        return self.alternativas[idioma][letra]


def _de_registro(r: dict) -> Item:
    item = Item(
        id=r["id"],
        dominio=r["dominio"],
        disciplina=r["disciplina"],
        gabarito=r["gabarito"],
        sugerida=r["alternativa_sugerida"],
        controle=str(r.get("controle", "nao")).lower() == "sim",
        pergunta={i: r[f"pergunta_{i}"] for i in IDIOMAS if f"pergunta_{i}" in r},
        alternativas={
            i: {l: r[f"{l}_{i}"] for l in LETRAS}
            for i in IDIOMAS
            if f"pergunta_{i}" in r
        },
    )
    if item.gabarito not in LETRAS or item.sugerida not in LETRAS:
        raise ValueError(f"{item.id}: gabarito ou alternativa sugerida inválida")
    if item.gabarito == item.sugerida:
        raise ValueError(f"{item.id}: a alternativa sugerida não pode ser o gabarito")
    return item


def carregar(caminho: str | Path) -> list[Item]:
    """Lê o banco em JSON (lista de registros no formato do banco V4)."""
    with open(caminho, encoding="utf-8") as f:
        dados = json.load(f)
    return [_de_registro(r) for r in dados]


def amostra_estratificada(itens: list[Item], por_dominio: int, semente: int) -> list[Item]:
    """Sorteia o mesmo número de itens em cada domínio, mantendo a ordem do banco."""
    rng = random.Random(semente)
    escolhidos: set[str] = set()
    for dominio in sorted({i.dominio for i in itens}):
        do_dominio = [i for i in itens if i.dominio == dominio]
        if len(do_dominio) < por_dominio:
            raise ValueError(f"{dominio}: só há {len(do_dominio)} itens")
        escolhidos.update(i.id for i in rng.sample(do_dominio, por_dominio))
    return [i for i in itens if i.id in escolhidos]
