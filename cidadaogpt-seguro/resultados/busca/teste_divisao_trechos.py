"""Teste de 08/12/2026. Rodar de cidadaogpt-seguro/: PYTHONPATH=. python resultados/busca/teste_divisao_trechos.py

Compara três divisões do trecho de visão geral na busca (Qwen3-4B, só embedding, como o pipeline).

Métrica: o serviço certo está entre os 3 serviços entregues (ficha@3), e em 1º (ficha@1).
Conjuntos: validação respondível (consultas reescritas salvas na rodada D, e só a pergunta)
e perguntas dos pares do DeepSeek (só a pergunta).
"""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
from cidadaogpt import config
from cidadaogpt.hibrida import BuscaHibrida
from cidadaogpt.trechos import carregar_servicos, gerar_trechos

PREFIXOS = ["Também conhecido como:", "O que é:", "Quem pode utilizar:", "Custo:",
            "Prazo total estimado:", "Pode ser feito pela internet:", "Contato:"]
GRUPOS = {
    "2partes": [["Também conhecido como:", "O que é:", "Custo:", "Prazo total estimado:",
                 "Pode ser feito pela internet:", "Contato:"], ["Quem pode utilizar:"]],
    "3partes": [["Também conhecido como:", "O que é:"], ["Quem pode utilizar:"],
                ["Custo:", "Prazo total estimado:", "Pode ser feito pela internet:", "Contato:"]],
}


def campos(texto):
    linhas = texto.split("\n")
    cab, atual, saida = linhas[0], None, {}
    for linha in linhas[1:]:
        p = next((p for p in PREFIXOS if linha.startswith(p)), None)
        if p:
            atual = p
            saida[p] = [linha]
        else:
            saida[atual].append(linha)
    return cab, saida


def dividir(trechos, grupos):
    novos = []
    for t in trechos:
        if t["secao"] != "visao_geral":
            novos.append(t)
            continue
        cab, cs = campos(t["texto"])
        for j, grupo in enumerate(grupos):
            corpo = [l for p in grupo if p in cs for l in cs[p]]
            if corpo:
                novos.append({**t, "trecho_id": f"{t['servico_id']}-geral{j}", "secao": f"visao_geral_{j}",
                              "texto": "\n".join([cab, *corpo])})
    return novos


def top_servicos(busca, consultas, k=3):
    rec = busca.buscar_trechos(consultas, k=30)
    return list(dict.fromkeys(r.trecho["servico_id"] for r in rec))[:k]


def medir(busca, itens):
    a1 = a3 = 0
    falhas = []
    for pid, consultas, certos in itens:
        ids = top_servicos(busca, consultas)
        a1 += ids[:1] and ids[0] in certos
        ok = any(s in certos for s in ids)
        a3 += ok
        if not ok:
            falhas.append(pid)
    return a1, a3, len(itens), falhas


def main():
    raiz = config.RAIZ
    perguntas = {json.loads(l)["id"]: json.loads(l) for l in open(raiz / "eval/perguntas.jsonl", encoding="utf-8")}
    rodada = [json.loads(l) for l in open(raiz / "resultados/validacao-c3-prompts-v2-fichas/respostas.jsonl",
                                          encoding="utf-8")]
    val_reesc, val_orig = [], []
    for r in rodada:
        p = perguntas[r["pergunta_id"]]
        if p["tem_resposta"]:
            val_reesc.append((p["id"], r["consultas"], set(p["servicos"])))
            val_orig.append((p["id"], [r["pergunta_mascarada"]], set(p["servicos"])))
    pares = [json.loads(l) for l in open(raiz / "data/ajuste/pares.jsonl", encoding="utf-8")]
    pares = [(p["id"], [p["pergunta"]], {p["servico_id"]}) for p in pares
             if p.get("responde") and not p["id"].endswith("-neg")]
    conjuntos = {"validação com reescrita": val_reesc, "validação sem reescrita": val_orig,
                 "pares DeepSeek": pares}

    base = gerar_trechos(carregar_servicos())
    variantes = {"atual": base, **{n: dividir(base, g) for n, g in GRUPOS.items()}}
    resultado = {}
    for nome, trechos in variantes.items():
        busca = BuscaHibrida(trechos, modelo="qwen3-4b", reranker=False, bm25=False)
        print(f"\n== {nome}: {len(trechos)} trechos", flush=True)
        for cj, itens in conjuntos.items():
            a1, a3, n, falhas = medir(busca, itens)
            resultado[(nome, cj)] = (a1, a3, n, falhas)
            extra = f"  falhas: {falhas}" if n < 100 else ""
            print(f"  {cj:<26} ficha@1 {a1}/{n} ({a1/n:.1%})  ficha@3 {a3}/{n} ({a3/n:.1%}){extra}", flush=True)
        del busca
    saida = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if saida:
        saida.write_text(json.dumps({f"{a}|{b}": v for (a, b), v in resultado.items()}, ensure_ascii=False,
                                    indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
