"""Comparação da recuperação (seção 5.2 da proposta).

Roda BM25, cada modelo de embedding (com e sem instrução: o 2×2 da proposta)
e a busca híbrida sobre o mesmo conjunto de perguntas, e grava
`resultados/busca/<nome>.json`, lido pela aba Busca da tela e pelo relatório.

Uso:
    python -m cidadaogpt.comparar_busca [--perguntas eval/perguntas.jsonl] [--particao validacao]
                                        [--modelos bge-m3 qwen3-0.6b qwen3-4b] [--nome prototipo]
                                        [--distratores data/corpus/distratores_<data>.json]
                                        [--palavras-chave]
"""

from __future__ import annotations

import argparse
import datetime as dt
import gc
import json
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.avaliar_busca import avaliar, carregar_perguntas
from cidadaogpt.busca import BM25
from cidadaogpt.trechos import carregar_servicos, gerar_trechos


def _liberar_gpu() -> None:
    gc.collect()
    try:
        import torch

        torch.cuda.empty_cache()
    except ImportError:
        pass


def comparar(perguntas: list[dict], trechos: list[dict], modelos: list[str], k: int = 5,
             reranker: bool = False) -> list[dict]:
    from cidadaogpt import densa
    from cidadaogpt.hibrida import BuscaHibrida

    linhas = []

    def registrar(nome, buscador, **extra):
        tabela = avaliar(buscador, perguntas, k=k, mostrar_erros=False)
        linhas.append({"buscador": nome, **extra, "metricas": tabela})
        total = tabela["total"]
        print(f"{nome:<42} R@1 {total['recall@1']:.2f}  R@{k} {total[f'recall@{k}']:.2f}  "
              f"MRR {total['mrr']:.2f}")

    registrar("BM25", BM25(trechos), tipo="lexical")
    for modelo in modelos:
        for instrucao in (False, True):
            buscador = densa.BuscaDensa(trechos, modelo=modelo, instrucao=instrucao)
            registrar(f"{modelo}{' + instrução' if instrucao else ''}", buscador,
                      tipo="densa", modelo=modelo, instrucao=instrucao)
            if reranker:
                so_densa = BuscaHibrida(trechos, modelo=modelo, instrucao=instrucao, reranker=True, bm25=False)
                registrar(f"{modelo}{' + instrução' if instrucao else ''} + re-ranker", so_densa,
                          tipo="densa+reranker", modelo=modelo, instrucao=instrucao)
                del so_densa
            hib = BuscaHibrida(trechos, modelo=modelo, instrucao=instrucao, reranker=False)
            registrar(f"híbrida {modelo}{' + instrução' if instrucao else ''}", hib,
                      tipo="hibrida", modelo=modelo, instrucao=instrucao)
            if reranker:
                hib.usar_reranker = True
                registrar(f"híbrida {modelo}{' + instrução' if instrucao else ''} + re-ranker", hib,
                          tipo="hibrida+reranker", modelo=modelo, instrucao=instrucao)
            del buscador, hib
        densa.carregar_modelo.cache_clear()
        _liberar_gpu()
    return linhas


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--perguntas", type=Path, default=config.PERGUNTAS_PROTOTIPO)
    parser.add_argument("--particao", default=None, help="validacao ou teste; vazio = todas")
    parser.add_argument("--modelos", nargs="+", default=["bge-m3", "qwen3-0.6b", "qwen3-4b"])
    parser.add_argument("--distratores", type=Path, default=None,
                        help="snapshot de outros órgãos acrescentado ao índice")
    parser.add_argument("--reranker", action="store_true")
    parser.add_argument("--palavras-chave", action="store_true",
                        help="acrescenta as palavras-chave da Carta ao trecho de visão geral")
    parser.add_argument("--nome", default=None)
    parser.add_argument("-k", type=int, default=5)
    args = parser.parse_args()

    perguntas = [p for p in carregar_perguntas(args.perguntas)
                 if p.get("tem_resposta", True) and (not args.particao or p.get("particao") == args.particao)]
    snapshot = config.snapshot()
    trechos = gerar_trechos(carregar_servicos(snapshot), palavras_chave=args.palavras_chave)
    n_distratores = 0
    if args.distratores:
        extras = gerar_trechos(carregar_servicos(args.distratores), palavras_chave=args.palavras_chave)
        n_distratores = len(extras)
        trechos += extras
    print(f"{len(perguntas)} perguntas, {len(trechos)} trechos ({n_distratores} de distratores)\n")

    linhas = comparar(perguntas, trechos, args.modelos, k=args.k, reranker=args.reranker)
    nome = args.nome or f"{args.perguntas.stem}_{dt.date.today().isoformat()}"
    if args.distratores:
        nome += "_distratores"
    if args.palavras_chave:
        nome += "_palavras-chave"
    saida = config.DIR_RESULTADOS / "busca" / f"{nome}.json"
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps({
        "data": dt.datetime.now().isoformat(timespec="seconds"),
        "perguntas": str(args.perguntas.relative_to(config.RAIZ)) if args.perguntas.is_relative_to(config.RAIZ)
        else str(args.perguntas),
        "particao": args.particao, "snapshot": snapshot.name, "n_trechos": len(trechos),
        "n_distratores": n_distratores, "palavras_chave": args.palavras_chave, "k": args.k, "linhas": linhas,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nGravado em {saida}")


if __name__ == "__main__":
    main()
