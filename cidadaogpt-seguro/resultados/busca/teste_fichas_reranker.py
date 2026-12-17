"""Teste de 08/12/2026. Rodar de cidadaogpt-seguro/: PYTHONPATH=. python resultados/busca/teste_fichas_reranker.py

Teste local: (1) entregar 3, 4 ou 5 fichas; (2) re-ranker por cross-encoder sobre os 30 melhores trechos.

Mesma busca do pipeline (Qwen3-4B com instrução, só embedding, fusão das consultas).
Primeiro calcula os candidatos com o embedding, libera a GPU e só então carrega o re-ranker
(um modelo grande por vez nos 12 GB). O re-ranker usa max_length=512 e lote 8, como em hibrida.py.
"""
import gc
import json
import statistics
import sys

sys.stdout.reconfigure(encoding="utf-8")
from cidadaogpt import config
from cidadaogpt.hibrida import BuscaHibrida
from cidadaogpt.trechos import carregar_servicos, fichas, gerar_trechos

KS = (3, 4, 5)


def conjuntos():
    raiz = config.RAIZ
    perguntas = {json.loads(l)["id"]: json.loads(l) for l in open(raiz / "eval/perguntas.jsonl", encoding="utf-8")}
    rodada = [json.loads(l) for l in open(raiz / "resultados/validacao-c3-prompts-v2-fichas/respostas.jsonl",
                                          encoding="utf-8")]
    reesc, orig = [], []
    for r in rodada:
        p = perguntas[r["pergunta_id"]]
        if p["tem_resposta"]:
            reesc.append((p["id"], r["consultas"], set(p["servicos"])))
            orig.append((p["id"], [r["pergunta_mascarada"]], set(p["servicos"])))
    pares = [json.loads(l) for l in open(raiz / "data/ajuste/pares.jsonl", encoding="utf-8")]
    pares = [(p["id"], [p["pergunta"]], {p["servico_id"]}) for p in pares
             if p.get("responde") and not p["id"].endswith("-neg")]
    return {"validação com reescrita": reesc, "validação sem reescrita": orig, "pares DeepSeek": pares}


def servicos(trechos, ordem):
    return list(dict.fromkeys(trechos[i]["servico_id"] for i in ordem))


def resumir(nome, itens, ordens, trechos):
    linha = []
    for k in KS:
        acertos = [pid for (pid, _, certos), o in zip(itens, ordens) if set(servicos(trechos, o)[:k]) & certos]
        linha.append(f"ficha@{k} {len(acertos)}/{len(itens)} ({len(acertos)/len(itens):.1%})")
    a1 = sum(servicos(trechos, o)[:1] and servicos(trechos, o)[0] in c for (_, _, c), o in zip(itens, ordens))
    falhas = [pid for (pid, _, c), o in zip(itens, ordens) if not set(servicos(trechos, o)[:3]) & c]
    extra = f"\n      fora das 3: {falhas}" if len(itens) < 100 else ""
    print(f"  {nome:<26} ficha@1 {a1}/{len(itens)} ({a1/len(itens):.1%})  " + "  ".join(linha) + extra, flush=True)


def main():
    trechos = gerar_trechos(carregar_servicos())
    idx = {t["trecho_id"]: i for i, t in enumerate(trechos)}
    cjs = conjuntos()

    busca = BuscaHibrida(trechos, modelo="qwen3-4b", reranker=False, bm25=False)
    candidatos = {nome: [[idx[r.trecho["trecho_id"]] for r in busca.buscar_trechos(c, k=30)] for _, c, _ in itens]
                  for nome, itens in cjs.items()}
    del busca
    from cidadaogpt import densa
    densa.carregar_modelo.cache_clear()
    gc.collect()
    import torch
    torch.cuda.empty_cache()

    print("\n== só embedding (como hoje)")
    for nome, itens in cjs.items():
        resumir(nome, itens, candidatos[nome], trechos)

    # tamanho do contexto entregue ao gerador (validação com reescrita)
    print("\n== tamanho das fichas entregues (validação com reescrita, caracteres)")
    for k in KS:
        tam = [sum(len(f["texto"]) for f in fichas(servicos(trechos, o)[:k], trechos))
               for o in candidatos["validação com reescrita"]]
        print(f"  {k} fichas: mediana {statistics.median(tam):,.0f}  máximo {max(tam):,}")

    from cidadaogpt.hibrida import _reranker
    import math
    rr = _reranker()
    print("\n== com re-ranker (bge-reranker-v2-m3 sobre os 30 melhores trechos)")
    for nome, itens in cjs.items():
        ordens = []
        for (_, consultas, _), cand in zip(itens, candidatos[nome]):
            notas = rr.predict([(consultas[0], trechos[i]["texto"]) for i in cand], batch_size=8,
                               activation_fn=None, show_progress_bar=False)
            nota = {i: 1 / (1 + math.exp(-float(n))) for i, n in zip(cand, notas)}
            ordens.append(sorted(cand, key=lambda i: -nota[i]))
        resumir(nome, itens, ordens, trechos)


if __name__ == "__main__":
    main()
