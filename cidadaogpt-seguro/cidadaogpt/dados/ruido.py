"""Ruído ortográfico por regras (estrato "com ruído").

Aplica, de forma determinística (semente por pergunta), erros comuns na escrita
informal em português: acentos e cedilha omitidos, trocas s/ss/ç/c/z e x/ch,
r final dos verbos omitido, abreviações (vc, pq, q, tb), letras duplicadas ou
omitidas e ausência de pontuação e maiúsculas.

Ex.: "Como solicito a certidão de tempo de contribuição?"
  -> "como solisito certidao tenpo de contribuiçao"
"""

from __future__ import annotations

import random
import re
import unicodedata

ABREVIACOES = {"você": "vc", "vocês": "vcs", "porque": "pq", "por que": "pq", "que": "q", "também": "tb",
               "para": "pra", "está": "ta", "estou": "to", "não": "nao", "quando": "qdo", "beleza": "blz"}
TROCAS = [(r"ss", "s"), (r"ç", "ss"), (r"ç", "s"), (r"c(?=[ei])", "s"), (r"s(?=[aeiou])", "z"),
          (r"x", "ch"), (r"ch", "x"), (r"g(?=[ei])", "j"), (r"lh", "li"), (r"m(?=[pb])", "n"), (r"qu", "k")]


def sem_acento(palavra: str, manter_cedilha: bool) -> str:
    saida = []
    for c in unicodedata.normalize("NFD", palavra):
        if unicodedata.combining(c) and not (manter_cedilha and c == "̧"):
            continue
        saida.append(c)
    return unicodedata.normalize("NFC", "".join(saida))


def ruido(texto: str, semente: int | str = 0, intensidade: float = 0.35) -> str:
    rng = random.Random(str(semente))
    t = texto.lower()
    for longa, curta in ABREVIACOES.items():
        if rng.random() < 0.7:
            t = re.sub(rf"\b{longa}\b", curta, t)
    palavras = []
    for p in re.findall(r"\w+|[^\w\s]", t):
        if not p[0].isalnum():
            continue  # sem pontuação
        if not p[0].isalpha():
            palavras.append(p)  # números ficam intactos: "5 meses", "58 anos" mudam a resposta
            continue
        if rng.random() < 0.8:
            p = sem_acento(p, manter_cedilha=rng.random() < 0.4)
        if len(p) > 3 and rng.random() < intensidade:
            padrao, troca = rng.choice(TROCAS)
            p = re.sub(padrao, troca, p, count=1)
        if len(p) > 4 and p.endswith(("ar", "er", "ir")) and rng.random() < 0.5:
            p = p[:-1]  # aposentar -> aposenta
        if len(p) > 5 and rng.random() < intensidade / 3:
            i = rng.randrange(1, len(p) - 1)
            p = p[:i] + p[i + 1:] if rng.random() < 0.5 else p[:i] + p[i] + p[i:]
        palavras.append(p)
    return " ".join(palavras)
