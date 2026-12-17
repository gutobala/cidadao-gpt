"""Busca híbrida: BM25 + embedding, fundidos por ranking recíproco (RRF).

Com várias consultas (a pergunta original e as variações da reescrita), cada
par consulta × buscador contribui com 1/(k + posição) para a nota do trecho.

Opcional: re-ranking dos candidatos por cross-encoder (bge-reranker-v2-m3),
ligado só se a validação mostrar ganho (CIDADAO_RERANKER=1).

Com `bm25=False` a busca usa só o embedding (a fusão vira a ordem densa,
combinada entre as consultas), para medir o embedding sozinho com re-ranker.

A confiança da recuperação, usada no limiar de abstenção, é a maior
similaridade de cosseno entre as consultas e o trecho mais bem colocado
(ou a nota do re-ranker, quando ligado): ao contrário da nota RRF, ela não
depende só da posição.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

from cidadaogpt import config
from cidadaogpt.busca import BM25
from cidadaogpt.densa import BuscaDensa


@dataclass
class Recuperado:
    trecho: dict
    nota: float                                  # nota final (RRF ou re-ranker)
    notas: dict = field(default_factory=dict)    # bm25, densa, rrf, reranker

    def json(self) -> dict:
        t = self.trecho
        return {"trecho_id": t["trecho_id"], "servico_id": t["servico_id"], "nome": t["nome"],
                "url": t.get("url"), "ultima_modificacao": t.get("ultima_modificacao"),
                "nota": round(self.nota, 4), "notas": {k: round(v, 4) for k, v in self.notas.items()}}


def rrf(rankings: list[list[int]], k: int = config.K_RRF) -> dict[int, float]:
    """Fusão por ranking recíproco: soma de 1/(k + posição), posição a partir de 1."""
    notas: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for posicao, indice in enumerate(ranking, 1):
            notas[indice] += 1.0 / (k + posicao)
    return dict(notas)


@lru_cache(maxsize=1)
def _reranker():
    import torch
    from sentence_transformers import CrossEncoder

    dispositivo = "cuda" if torch.cuda.is_available() else "cpu"
    tipo = torch.float16 if dispositivo == "cuda" else torch.float32
    # 512 tokens bastam para julgar a relevância e mantêm o re-ranker dentro dos 12 GB da GPU.
    return CrossEncoder(config.RERANKER, device=dispositivo, max_length=512, model_kwargs={"dtype": tipo})


class BuscaHibrida:
    def __init__(self, trechos: list[dict], modelo: str = config.EMBEDDING, instrucao: bool | None = None,
                 reranker: bool = config.USAR_RERANKER, profundidade: int = 50, bm25: bool = True):
        self.trechos = trechos
        if instrucao is None:
            instrucao = modelo.startswith("qwen3")
        self.bm25 = BM25(trechos) if bm25 else None
        self.densa = BuscaDensa(trechos, modelo=modelo, instrucao=instrucao)
        self.usar_reranker = reranker
        self.profundidade = profundidade
        self.descricao = f"{'híbrida (BM25 + ' if bm25 else 'densa ('}{modelo}" \
                         f"{' com instrução' if instrucao else ''}{' + re-ranker' if reranker else ''})"

    def buscar_trechos(self, consultas: list[str] | str, k: int = config.K_TRECHOS) -> list[Recuperado]:
        if isinstance(consultas, str):
            consultas = [consultas]
        rankings, cos_max = [], defaultdict(float)
        bm25_max = defaultdict(float)
        for consulta in consultas:
            notas_densa = self.densa.pontuar(consulta)
            ordem_densa = sorted(range(len(self.trechos)), key=lambda i: -notas_densa[i])[:self.profundidade]
            if self.bm25:
                notas_bm25 = self.bm25.pontuar(consulta)
                ordem_bm25 = sorted(range(len(self.trechos)), key=lambda i: -notas_bm25[i])[:self.profundidade]
                rankings += [ordem_bm25, ordem_densa]
            else:
                notas_bm25, ordem_bm25 = [0.0] * len(self.trechos), []
                rankings.append(ordem_densa)
            for i in set(ordem_bm25) | set(ordem_densa):
                cos_max[i] = max(cos_max[i], notas_densa[i])
                bm25_max[i] = max(bm25_max[i], notas_bm25[i])
        fundido = rrf(rankings)
        candidatos = sorted(fundido, key=lambda i: -fundido[i])

        if self.usar_reranker:
            candidatos = candidatos[:max(k, 30)]
            pares = [(consultas[0], self.trechos[i]["texto"]) for i in candidatos]
            notas_rr = _reranker().predict(pares, batch_size=8, activation_fn=None)
            import math
            rr = {i: 1 / (1 + math.exp(-float(n))) for i, n in zip(candidatos, notas_rr)}
            candidatos = sorted(candidatos, key=lambda i: -rr[i])
            return [Recuperado(self.trechos[i], rr[i], {"bm25": bm25_max[i], "densa": cos_max[i],
                                                         "rrf": fundido[i], "reranker": rr[i]})
                    for i in candidatos[:k]]

        return [Recuperado(self.trechos[i], fundido[i], {"bm25": bm25_max[i], "densa": cos_max[i],
                                                         "rrf": fundido[i]})
                for i in candidatos[:k]]

    @staticmethod
    def confianca(recuperados: list[Recuperado]) -> float:
        """Confiança da recuperação, de 0 a 1, para o limiar de abstenção."""
        if not recuperados:
            return 0.0
        topo = recuperados[0].notas
        return float(topo.get("reranker", topo.get("densa", 0.0)))

    def buscar_servicos(self, consulta: str, k: int = 5) -> list[tuple[str, float, dict]]:
        """Top-k serviços (mesma interface do BM25, para a avaliação da busca)."""
        vistos: dict[str, tuple[float, dict]] = {}
        for r in self.buscar_trechos([consulta], k=max(k * 6, 30)):
            sid = r.trecho["servico_id"]
            if sid not in vistos:
                vistos[sid] = (r.nota, r.trecho)
        return [(sid, nota, trecho) for sid, (nota, trecho) in list(vistos.items())[:k]]
