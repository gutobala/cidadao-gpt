"""Índice de Flesch adaptado ao português (Martins et al., 1996):

    IF = 248,835 − 1,015 × (palavras / frases) − 84,6 × (sílabas / palavras)

Faixas usuais: 75–100 muito fácil; 50–75 fácil; 25–50 difícil; 0–25 muito difícil.

A contagem de sílabas é uma aproximação por grupos vocálicos, com regras para
hiato (vogal acentuada depois de outra vogal; duas vogais fortes seguidas) e
ditongos nasais (ão, ãe, õe). Erra em hiatos sem acento gráfico (ex.: "dia"),
o que afeta igualmente as condições comparadas.
"""

from __future__ import annotations

import re

VOGAIS = set("aeiouáéíóúâêôãõàü")
ACENTUADAS = set("áéíóúâêô")
FORTES = set("aeoáéóâêôãõ")
RE_PALAVRA = re.compile(r"[A-Za-zÀ-ÿ]+")
RE_FRASE = re.compile(r"[.!?;:]+|\n+")


def contar_silabas(palavra: str) -> int:
    p = palavra.lower()
    p = re.sub(r"(?<=[qg])u(?=[eiéí])", "", p)  # "que", "gui": u mudo
    silabas, anterior = 0, ""
    for c in p:
        if c in VOGAIS:
            if anterior == "":
                silabas += 1
            elif c in ACENTUADAS and c not in "âêô":
                silabas += 1                      # sa-ú-de, pa-ís
            elif anterior in FORTES and c in FORTES and anterior not in "ãõ":
                silabas += 1                      # le-ão, po-e-ma, á-re-a
            anterior = c
        else:
            anterior = ""
    return max(silabas, 1)


def palavras(texto: str) -> list[str]:
    return RE_PALAVRA.findall(texto)


def frases(texto: str) -> list[str]:
    return [f for f in RE_FRASE.split(texto) if RE_PALAVRA.search(f)]


def flesch(texto: str) -> float | None:
    """Índice de Flesch do texto; None se não houver palavras."""
    pal = palavras(texto)
    if not pal:
        return None
    n_frases = max(len(frases(texto)), 1)
    silabas = sum(contar_silabas(p) for p in pal)
    return 248.835 - 1.015 * (len(pal) / n_frases) - 84.6 * (silabas / len(pal))


def faixa(indice: float | None) -> str:
    if indice is None:
        return "—"
    if indice >= 75:
        return "muito fácil"
    if indice >= 50:
        return "fácil"
    if indice >= 25:
        return "difícil"
    return "muito difícil"
