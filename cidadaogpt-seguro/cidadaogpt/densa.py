"""Busca densa: modelos de embedding abertos, executados na GPU local.

Os vetores dos trechos ficam salvos em `cache/embeddings/` (o índice vetorial
local); só são recalculados se o texto dos trechos mudar.

A instrução de tarefa segue o formato do Qwen3-Embedding ("Instruct: ...\\nQuery:").
O BGE-M3 não foi treinado com instruções; roda com e sem a mesma instrução e
serve de controle no experimento 2×2 (seção 5.2 da proposta).
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from functools import lru_cache

import numpy as np

from cidadaogpt import config

MODELOS = {
    "bge-m3": "BAAI/bge-m3",
    "qwen3-0.6b": "Qwen/Qwen3-Embedding-0.6B",
    "qwen3-4b": "Qwen/Qwen3-Embedding-4B",
}
TAREFA = ("Dada a pergunta de um cidadão, encontre o trecho da Carta de Serviços "
          "do gov.br que responde a ela")
PREFIXO_INSTRUCAO = f"Instruct: {TAREFA}\nQuery:"


def dispositivo() -> str:
    """Onde o embedding roda: o que o `.env` mandar (CIDADAO_BUSCA_DISPOSITIVO) ou, se vazio, a GPU, se houver."""
    if config.BUSCA_DISPOSITIVO:
        return config.BUSCA_DISPOSITIVO
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


@lru_cache(maxsize=1)
def carregar_modelo(nome: str):
    """Um modelo por vez na GPU (o cache guarda só o último)."""
    import torch
    from sentence_transformers import SentenceTransformer

    disp = dispositivo()
    tipo = torch.float16 if disp.startswith("cuda") else torch.float32
    return SentenceTransformer(MODELOS[nome], device=disp, model_kwargs={"dtype": tipo})


def _assinatura(trechos: list[dict]) -> str:
    h = hashlib.sha256()
    for t in trechos:
        h.update(t["trecho_id"].encode())
        h.update(t["texto"].encode())
    return h.hexdigest()[:16]


class BuscaDensa:
    def __init__(self, trechos: list[dict], modelo: str = "bge-m3", instrucao: bool = False,
                 lote: int = 16):
        if modelo not in MODELOS:
            raise ValueError(f"Embedding desconhecido: {modelo}. Opções: {', '.join(MODELOS)}")
        self.trechos = trechos
        self.nome_modelo = modelo
        self.instrucao = instrucao
        self.modelo = carregar_modelo(modelo)
        self.vetores = self._indexar(lote)

    def _indexar(self, lote: int) -> np.ndarray:
        pasta = config.DIR_CACHE / "embeddings"
        pasta.mkdir(parents=True, exist_ok=True)
        arquivo = pasta / f"{self.nome_modelo}_{_assinatura(self.trechos)}.npy"
        if arquivo.exists():
            return np.load(arquivo)
        vetores = self.modelo.encode([t["texto"] for t in self.trechos], batch_size=lote,
                                     normalize_embeddings=True, show_progress_bar=True,
                                     convert_to_numpy=True).astype(np.float32)
        np.save(arquivo, vetores)
        return vetores

    def codificar_consulta(self, consulta: str) -> np.ndarray:
        prompt = PREFIXO_INSTRUCAO if self.instrucao else None
        return self.modelo.encode([consulta], prompt=prompt, normalize_embeddings=True,
                                  convert_to_numpy=True)[0].astype(np.float32)

    def pontuar(self, consulta: str) -> list[float]:
        """Similaridade de cosseno entre a consulta e cada trecho."""
        return (self.vetores @ self.codificar_consulta(consulta)).tolist()

    def buscar_servicos(self, consulta: str, k: int = 5) -> list[tuple[str, float, dict]]:
        """Top-k serviços, cada um pontuado pelo seu melhor trecho (mesma interface do BM25)."""
        melhor: dict[str, tuple[float, dict]] = defaultdict(lambda: (-2.0, {}))
        for nota, trecho in zip(self.pontuar(consulta), self.trechos):
            if nota > melhor[trecho["servico_id"]][0]:
                melhor[trecho["servico_id"]] = (nota, trecho)
        ordem = sorted(melhor.items(), key=lambda kv: kv[1][0], reverse=True)[:k]
        return [(sid, nota, trecho) for sid, (nota, trecho) in ordem]
