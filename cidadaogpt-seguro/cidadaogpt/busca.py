"""Busca lexical BM25 sobre os trechos, com ranking por serviço.

Linha de base sem dependências externas. A busca densa (embeddings) e a
híbrida entram depois, com a mesma interface `buscar_servicos`.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict

RE_PALAVRA = re.compile(r"[a-z0-9]+")

STOPWORDS = set("""
a ao aos as ate com como da das de do dos e ela ele em entre era essa esse esta
este eu foi for ha isso ja la lhe mais mas me meu minha muito na nas nao no nos
o os ou para pela pelas pelo pelos por pra pro qual quando que quem se sem ser
seu sua sao so tem ter um uma uns umas voce vc ai aquele aquela aquilo tb tbm
""".split())


def sem_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def tokenizar(texto: str, prefixo: int | None = 6) -> list[str]:
    """Minúsculas, sem acentos, sem stopwords; `prefixo` trunca as palavras
    (radicalização simples: 'demitido' e 'demissão' viram 'demiti'/'demiss')."""
    palavras = RE_PALAVRA.findall(sem_acentos(texto.lower()))
    palavras = [p for p in palavras if p not in STOPWORDS and len(p) > 1]
    if prefixo:
        palavras = [p[:prefixo] for p in palavras]
    return palavras


class BM25:
    def __init__(self, trechos: list[dict], k1: float = 1.5, b: float = 0.75, prefixo: int | None = 6):
        self.trechos = trechos
        self.k1, self.b, self.prefixo = k1, b, prefixo
        self.docs = [Counter(tokenizar(t["texto"], prefixo)) for t in trechos]
        self.tamanhos = [sum(d.values()) for d in self.docs]
        self.media = sum(self.tamanhos) / len(self.tamanhos)
        df = Counter(termo for d in self.docs for termo in d)
        n = len(self.docs)
        self.idf = {termo: math.log(1 + (n - f + 0.5) / (f + 0.5)) for termo, f in df.items()}

    def pontuar(self, consulta: str) -> list[float]:
        termos = tokenizar(consulta, self.prefixo)
        notas = []
        for doc, tamanho in zip(self.docs, self.tamanhos):
            nota = 0.0
            for termo in termos:
                f = doc.get(termo)
                if f:
                    nota += self.idf[termo] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * tamanho / self.media))
            notas.append(nota)
        return notas

    def buscar_servicos(self, consulta: str, k: int = 5) -> list[tuple[str, float, dict]]:
        """Top-k serviços, cada um pontuado pelo seu melhor trecho."""
        melhor: dict[str, tuple[float, dict]] = defaultdict(lambda: (-1.0, {}))
        for nota, trecho in zip(self.pontuar(consulta), self.trechos):
            if nota > melhor[trecho["servico_id"]][0]:
                melhor[trecho["servico_id"]] = (nota, trecho)
        ordem = sorted(melhor.items(), key=lambda kv: kv[1][0], reverse=True)[:k]
        return [(sid, nota, trecho) for sid, (nota, trecho) in ordem]
