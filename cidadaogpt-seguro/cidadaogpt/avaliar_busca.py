"""Mede a recuperação de serviços: Recall@1, Recall@5 e MRR, por estrato.

Uso:
    python -m cidadaogpt.avaliar_busca [--perguntas eval/perguntas_prototipo.jsonl] [--prefixo 6]
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from cidadaogpt.busca import BM25
from cidadaogpt.trechos import carregar_servicos, gerar_trechos

RAIZ = Path(__file__).resolve().parent.parent


def carregar_perguntas(caminho: Path) -> list[dict]:
    return [json.loads(linha) for linha in caminho.read_text(encoding="utf-8").splitlines() if linha.strip()]


def avaliar(indice: BM25, perguntas: list[dict], k: int = 5, mostrar_erros: bool = True) -> dict:
    por_estrato: dict[str, list[tuple[int, int, float]]] = defaultdict(list)
    for p in perguntas:
        resultado = indice.buscar_servicos(p["pergunta"], k=k)
        ids = [sid for sid, _, _ in resultado]
        posicao = next((i for i, sid in enumerate(ids, 1) if sid in p["servicos"]), None)
        acerto1 = int(posicao == 1)
        acertok = int(posicao is not None)
        rr = 1 / posicao if posicao else 0.0
        por_estrato[p["estrato"]].append((acerto1, acertok, rr))
        if mostrar_erros and not acerto1:
            onde = f"posição {posicao}" if posicao else f"fora do top-{k}"
            print(f"[{p['id']}] {p['pergunta']}  ->  esperado {p['servicos']} ({onde})")
            for sid, nota, trecho in resultado[:3]:
                print(f"      {nota:6.2f}  {sid:>6}  {trecho['nome']}")

    def resumo(linhas):
        n = len(linhas)
        return {"n": n, "recall@1": sum(a for a, _, _ in linhas) / n,
                f"recall@{k}": sum(b for _, b, _ in linhas) / n, "mrr": sum(c for _, _, c in linhas) / n}

    tabela = {estrato: resumo(linhas) for estrato, linhas in sorted(por_estrato.items())}
    tabela["total"] = resumo([x for linhas in por_estrato.values() for x in linhas])
    return tabela


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--perguntas", type=Path, default=RAIZ / "eval" / "perguntas_prototipo.jsonl")
    parser.add_argument("--prefixo", type=int, default=6, help="truncamento das palavras; 0 desliga")
    parser.add_argument("-k", type=int, default=5)
    args = parser.parse_args()

    trechos = gerar_trechos(carregar_servicos())
    indice = BM25(trechos, prefixo=args.prefixo or None)
    tabela = avaliar(indice, carregar_perguntas(args.perguntas), k=args.k)

    print(f"\nBM25 (prefixo={args.prefixo or 'sem'}) sobre {len(trechos)} trechos")
    print(f"{'estrato':<10}{'n':>4}{'R@1':>8}{f'R@{args.k}':>8}{'MRR':>8}")
    for estrato, m in tabela.items():
        print(f"{estrato:<10}{m['n']:>4}{m['recall@1']:>8.2f}{m[f'recall@{args.k}']:>8.2f}{m['mrr']:>8.2f}")


if __name__ == "__main__":
    main()
