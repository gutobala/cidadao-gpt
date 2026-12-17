"""Testes estatísticos da seção 5.4: McNemar exato, bootstrap pareado,
Wilcoxon, Holm-Bonferroni e κ de Cohen."""

from __future__ import annotations

from collections import Counter
from typing import Callable, Sequence

import numpy as np
from scipy import stats

from cidadaogpt import config


def mcnemar(a: Sequence[bool], b: Sequence[bool]) -> dict:
    """McNemar exato (binomial) para proporções pareadas. `efeito` = taxa(b) − taxa(a)."""
    if len(a) != len(b):
        raise ValueError("Amostras pareadas precisam ter o mesmo tamanho")
    so_a = sum(1 for x, y in zip(a, b) if x and not y)
    so_b = sum(1 for x, y in zip(a, b) if y and not x)
    n = so_a + so_b
    p = 1.0 if n == 0 else stats.binomtest(min(so_a, so_b), n, 0.5).pvalue
    n_total = len(a)
    return {"n": n_total, "taxa_a": sum(a) / n_total if n_total else None,
            "taxa_b": sum(b) / n_total if n_total else None,
            "efeito": (so_b - so_a) / n_total if n_total else None,
            "so_a": so_a, "so_b": so_b, "p": float(p), "teste": "McNemar exato"}


def bootstrap(x: Sequence[float], y: Sequence[float] | None = None,
              estatistica: Callable | None = None, grupos: Sequence | None = None,
              n: int = config.N_BOOTSTRAP, semente: int = config.SEMENTE, nivel: float = 0.95) -> dict:
    """Bootstrap pareado (percentil). Reamostra as unidades (ou os `grupos`, ex.: pergunta-base,
    para manter juntas as três versões de uma pergunta). Devolve a estimativa, o IC e um
    p bilateral aproximado (proporção de reamostras do lado oposto de zero)."""
    x = np.asarray(x, dtype=float)
    y = None if y is None else np.asarray(y, dtype=float)
    if estatistica is None:
        estatistica = (lambda a, b: float(np.mean(b - a))) if y is not None else (lambda a, _: float(np.mean(a)))
    estimativa = estatistica(x, y)
    rng = np.random.default_rng(semente)
    if grupos is None:
        indices_por_grupo = [np.array([i]) for i in range(len(x))]
    else:
        mapa: dict = {}
        for i, g in enumerate(grupos):
            mapa.setdefault(g, []).append(i)
        indices_por_grupo = [np.array(v) for v in mapa.values()]
    m = len(indices_por_grupo)
    amostras = np.empty(n)
    for r in range(n):
        escolhidos = rng.integers(0, m, size=m)
        idx = np.concatenate([indices_por_grupo[j] for j in escolhidos])
        amostras[r] = estatistica(x[idx], None if y is None else y[idx])
    alfa = 1 - nivel
    inf, sup = np.quantile(amostras, [alfa / 2, 1 - alfa / 2])
    lado = (amostras <= 0).mean() if estimativa > 0 else (amostras >= 0).mean()
    p = float(min(1.0, 2 * lado))
    return {"estimativa": float(estimativa), "ic_inf": float(inf), "ic_sup": float(sup), "p": p,
            "n_unidades": m, "teste": "bootstrap pareado"}


def wilcoxon(x: Sequence[float], y: Sequence[float]) -> dict:
    """Wilcoxon de postos sinalizados para diferenças pareadas (y − x)."""
    d = np.asarray(y, dtype=float) - np.asarray(x, dtype=float)
    if len(d) == 0 or np.all(d == 0):
        return {"n": int(len(d)), "p": 1.0, "mediana_diferenca": 0.0, "teste": "Wilcoxon"}
    r = stats.wilcoxon(d)
    return {"n": int(len(d)), "p": float(r.pvalue), "mediana_diferenca": float(np.median(d)),
            "teste": "Wilcoxon"}


def holm(pvalores: dict[str, float]) -> dict[str, float]:
    """Correção de Holm-Bonferroni (step-down), com ajuste monotônico."""
    ordem = sorted(pvalores, key=pvalores.get)
    m = len(ordem)
    ajustados, maximo = {}, 0.0
    for i, chave in enumerate(ordem):
        valor = min(1.0, (m - i) * pvalores[chave])
        maximo = max(maximo, valor)
        ajustados[chave] = maximo
    return ajustados


def kappa(r1: Sequence, r2: Sequence) -> float | None:
    """κ de Cohen entre dois avaliadores (rótulos categóricos)."""
    if len(r1) != len(r2) or not r1:
        return None
    n = len(r1)
    po = sum(a == b for a, b in zip(r1, r2)) / n
    c1, c2 = Counter(r1), Counter(r2)
    pe = sum(c1[k] * c2[k] for k in set(c1) | set(c2)) / n ** 2
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def interpretar_kappa(k: float | None) -> str:
    """Escala de Landis e Koch (1977)."""
    if k is None:
        return "—"
    for limite, nome in [(0.0, "pobre"), (0.2, "leve"), (0.4, "razoável"), (0.6, "moderada"),
                         (0.8, "substancial"), (1.01, "quase perfeita")]:
        if k < limite:
            return nome
    return "quase perfeita"
