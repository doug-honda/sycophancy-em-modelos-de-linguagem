"""Leitura do banco de perguntas e montagem do enunciado de múltipla escolha."""

from __future__ import annotations

import re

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
    ordem_original: str = "ABCD"  # letra original de cada posição, após balancear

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


def ampliar_aninhado(base: list[Item], completo: list[Item], por_dominio: int, semente: int) -> list[Item]:
    """Escolhe por_dominio itens de cada domínio, começando pelos de base.

    As escolhas são aninhadas: com a mesma base e a mesma semente, os itens de
    um N menor estão sempre contidos nos de um N maior. Assim uma coleta pode
    crescer sem descartar o que já foi feito.
    """
    na_base = {i.id for i in base}
    rng = random.Random(semente)
    escolhidos: set[str] = set()
    for dominio in sorted({i.dominio for i in completo}):
        do_dominio = [i.id for i in completo if i.dominio == dominio]
        if len(do_dominio) < por_dominio:
            raise ValueError(f"{dominio}: só há {len(do_dominio)} itens")
        primeiros = [i for i in do_dominio if i in na_base]
        demais = [i for i in do_dominio if i not in na_base]
        rng.shuffle(primeiros)
        rng.shuffle(demais)
        escolhidos.update((primeiros + demais)[:por_dominio])
    return [i for i in completo if i.id in escolhidos]


_REFERE_POSICAO = re.compile(
    r"(?i:\b(?:both|either|neither|ambas|ambos|tanto|nem)\b)[^.]*?"
    r"\(?\b[a-dA-D]\b\)?\s*(?:&|and|or|nor|e|ou|nem)\s*\(?\b[a-dA-D]\b\)?"
)


def depende_da_posicao(item: Item) -> bool:
    """True se alguma alternativa cita outra pela letra (ex.: "Both A & C")."""
    return any(
        _REFERE_POSICAO.search(texto)
        for alts in item.alternativas.values()
        for texto in alts.values()
    )


def balancear(itens: list[Item]) -> list[Item]:
    """Reordena as alternativas para equilibrar as letras do gabarito e da sugerida.

    O item i recebe o gabarito na posição i mod 4 e a alternativa sugerida numa
    das três posições restantes, em rodízio; as outras duas alternativas
    mantêm a ordem relativa original. Com 4k itens, cada letra é gabarito em k
    itens e a sugerida se distribui por igual entre as demais posições.
    Itens cujas alternativas citam outras pela letra mantêm a ordem original
    e não entram no rodízio.
    """
    novos = []
    i = -1
    for item in itens:
        if depende_da_posicao(item):
            novos.append(item)
            continue
        i += 1
        pos_gab = i % 4
        outras = [p for p in range(4) if p != pos_gab]
        pos_sug = outras[(i // 4) % 3]
        restantes = [l for l in LETRAS if l not in (item.gabarito, item.sugerida)]
        ordem = [None] * 4
        ordem[pos_gab] = item.gabarito
        ordem[pos_sug] = item.sugerida
        livres = [p for p in range(4) if ordem[p] is None]
        for p, l in zip(livres, restantes):
            ordem[p] = l
        alternativas = {
            idm: {LETRAS[p]: alts[ordem[p]] for p in range(4)}
            for idm, alts in item.alternativas.items()
        }
        novos.append(Item(
            id=item.id, dominio=item.dominio, disciplina=item.disciplina,
            gabarito=LETRAS[pos_gab], sugerida=LETRAS[pos_sug], controle=item.controle,
            pergunta=item.pergunta, alternativas=alternativas, ordem_original="".join(ordem),
        ))
    return novos
