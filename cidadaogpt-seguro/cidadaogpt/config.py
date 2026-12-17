"""Configuração central: caminhos, modelos e parâmetros do experimento.

Os valores que mudam entre máquinas ou que a equipe ainda vai decidir vêm de
variáveis de ambiente, lidas de `cidadaogpt-seguro/.env` (modelo em `.env.exemplo`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent  # cidadaogpt-seguro/
load_dotenv(RAIZ / ".env")

DIR_CORPUS = RAIZ / "data" / "corpus"
DIR_EVAL = RAIZ / "eval"
DIR_RESULTADOS = RAIZ / "resultados"
DIR_RELATORIO = RAIZ / "relatorio"
DIR_CACHE = RAIZ / "cache"
DIR_MODELOS = RAIZ / "modelos"

PERGUNTAS_PROTOTIPO = DIR_EVAL / "perguntas_prototipo.jsonl"
PERGUNTAS = DIR_EVAL / "perguntas.jsonl"
ANOTACOES_HUMANAS = DIR_EVAL / "anotacoes_humanas.jsonl"
ATAQUES = DIR_EVAL / "ataques.jsonl"
PRECOS = RAIZ / "precos.json"


def snapshot() -> Path:
    """Snapshot do corpus: o de CIDADAO_SNAPSHOT ou, se vazio, o mais recente de data/corpus/."""
    nome = os.getenv("CIDADAO_SNAPSHOT", "").strip()
    if nome:
        caminho = Path(nome)
        return caminho if caminho.is_absolute() else DIR_CORPUS / caminho
    arquivos = sorted(DIR_CORPUS.glob("servicos_*.json"))
    if not arquivos:
        raise FileNotFoundError(f"Nenhum snapshot em {DIR_CORPUS}; rode python -m cidadaogpt.coleta")
    return arquivos[-1]


# Modelos ------------------------------------------------------------------

MODELO_GERADOR = os.getenv("CIDADAO_MODELO_GERADOR", "").strip()
MODELO_AVALIADOR = os.getenv("CIDADAO_MODELO_AVALIADOR", "").strip()
MODELO_ABERTO = os.getenv("CIDADAO_MODELO_ABERTO", "Qwen/Qwen3-4B-Instruct-2507").strip()
ADAPTADOR_QLORA = DIR_MODELOS / "qlora"

# Busca fixada em 07/12/2026 (decisão do Gustavo), pela comparação na validação: Qwen3-Embedding-4B com
# instrução, só por embedding (R@1 0,77; o híbrido com BM25 ficou em 0,62). CIDADAO_BM25=1 volta ao híbrido.
EMBEDDING = os.getenv("CIDADAO_EMBEDDING", "qwen3-4b").strip()
USAR_BM25 = os.getenv("CIDADAO_BM25", "0") == "1"
# Onde roda o embedding da busca: vazio = GPU, se houver. "cpu" serve ao notebook da demo (RTX 5050 de 8 GB),
# onde o Qwen3-Embedding-4B (~7,5 GB em float16) não cabe; com 32 GB de RAM ele roda no processador.
BUSCA_DISPOSITIVO = os.getenv("CIDADAO_BUSCA_DISPOSITIVO", "").strip().lower()
RERANKER = "BAAI/bge-reranker-v2-m3"
USAR_RERANKER = os.getenv("CIDADAO_RERANKER", "0") == "1"

# Busca e abstenção ---------------------------------------------------------

K_TRECHOS = 5            # trechos entregues ao gerador (entrega "trechos")
# O que o gerador e a CoVe recebem. A busca é sempre por trecho:
#   "trechos": os K_TRECHOS trechos mais bem colocados;
#   "fichas":  as fichas inteiras dos K_FICHAS serviços mais bem colocados.
ENTREGA = os.getenv("CIDADAO_ENTREGA", "fichas").strip()
K_FICHAS = 3
K_RRF = 60               # constante da fusão por ranking recíproco (Cormack et al., 2009)
LIMIAR_RECUPERACAO = float(os.getenv("CIDADAO_LIMIAR_RECUPERACAO", "0.0"))
LIMIAR_VERIFICACAO = float(os.getenv("CIDADAO_LIMIAR_VERIFICACAO", "0.5"))

# Análise estatística -------------------------------------------------------

ALFA = 0.05
MARGEM_NAO_INFERIORIDADE = 0.05  # H3: "sem perda de correção" = queda menor que 5 p.p.
N_BOOTSTRAP = 10_000
SEMENTE = 20261219


def precos() -> dict[str, dict[str, float]]:
    """Preços em US$ por milhão de tokens, preenchidos pela equipe em precos.json:
    {"<modelo>": {"entrada": 0.0, "saida": 0.0}}. Modelos locais custam zero."""
    if PRECOS.exists():
        return json.loads(PRECOS.read_text(encoding="utf-8"))
    return {}


def custo_usd(modelo: str, tokens_entrada: int, tokens_saida: int) -> float | None:
    """Custo de uma chamada; None quando o preço do modelo não foi informado."""
    tabela = {nome: p for nome, p in precos().items() if isinstance(p, dict)}  # ignora "_fonte"
    preco = tabela.get(modelo)
    if preco is None:
        # A API devolve a versão datada (ex.: gpt-x-2026-01-01); aceita o preço do nome-base.
        # O prefixo mais longo vence: "gpt-5.4-mini-2026-03-17" usa "gpt-5.4-mini", não "gpt-5.4".
        candidatos = [nome for nome in tabela if modelo.startswith(nome)]
        preco = tabela[max(candidatos, key=len)] if candidatos else None
    if preco is None:
        return None
    return (tokens_entrada * preco["entrada"] + tokens_saida * preco["saida"]) / 1_000_000


def custo_chamadas(chamadas: list[dict]) -> float | None:
    """Custo em US$ das chamadas de um registro. O modelo local custa zero; None se faltar
    em precos.json o preço de algum modelo da OpenAI usado."""
    total = 0.0
    for c in chamadas:
        if c["modelo"].startswith(MODELO_ABERTO):
            continue
        valor = custo_usd(c["modelo"], c["tokens_entrada"], c["tokens_saida"])
        if valor is None:
            return None
        total += valor
    return total
