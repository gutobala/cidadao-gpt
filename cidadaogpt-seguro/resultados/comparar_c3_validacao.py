"""Compara as rodadas da C3 na validação (sem e com as avaliações do juiz)."""
import json
import statistics as st
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
from cidadaogpt import config  # noqa: E402
from cidadaogpt.avaliacao.metricas import ler_jsonl  # noqa: E402

RODADAS = {"A: prompts antigos + 5 trechos": "validacao-c3-prompts-antigos-trechos",
           "B: prompts novos + 5 trechos": "validacao-c3-prompts-novos-trechos",
           "C: prompts novos + 3 fichas": "validacao-c3-prompts-novos-fichas",
           "D: prompts corrigidos + 3 fichas": "validacao-c3-prompts-v2-fichas"}
perguntas = {p["id"]: p for p in ler_jsonl(config.PERGUNTAS)}


def pct(x, n):
    return f"{100 * x / n:.0f}% ({x}/{n})" if n else "-"


def custo(r):
    return sum(config.custo_usd(c["modelo"], c["tokens_entrada"], c["tokens_saida"]) or 0 for c in r["chamadas"])


for nome, pasta in RODADAS.items():
    regs = [r for r in ler_jsonl(config.DIR_RESULTADOS / pasta / "respostas.jsonl") if not r.get("erro")]
    if not regs:
        continue
    com = [r for r in regs if perguntas[r["pergunta_id"]].get("tem_resposta")]
    sem = [r for r in regs if not perguntas[r["pergunta_id"]].get("tem_resposta")]
    resp = [r for r in com if r["respondeu"]]
    confs = [r["conf_verificacao"] for r in resp if r.get("conf_verificacao") is not None]
    palavras = [len(r["resposta"].split()) for r in resp]
    print(f"\n{nome}  ({len(regs)} respostas, {sum(bool(r.get('erro')) for r in regs)} erros)")
    print(f"  responde quando há resposta: {pct(len(resp), len(com))}")
    for e in ("formal", "informal", "ruido"):
        c = [r for r in com if r["estrato"] == e]
        print(f"     {e:<9} {pct(sum(r['respondeu'] for r in c), len(c))}")
    print(f"  recusa quando não há resposta: {pct(sum(not r['respondeu'] for r in sem), len(sem))}")
    if confs:
        print(f"  confiança da CoVe (respondidas): média {st.mean(confs):.2f}; abaixo de 0,5: {pct(sum(c < 0.5 for c in confs), len(confs))}")
    print(f"  revisadas pela CoVe: {pct(sum(bool(r.get('revisada')) for r in resp), len(resp))}")
    if palavras:
        print(f"  palavras por resposta: mediana {st.median(palavras):.0f}, máximo {max(palavras)}")
    print(f"  custo da geração: US$ {sum(custo(r) for r in regs):.3f} (US$ {st.mean(custo(r) for r in regs):.4f} por pergunta)")
    av = {a["registro_id"]: a for a in ler_jsonl(config.DIR_RESULTADOS / pasta / "avaliacoes.jsonl")}
    julgadas = [av[r["id"]] for r in resp if r["id"] in av and av[r["id"]].get("correta") is not None]
    if julgadas:
        corretas = sum(a["correta"] for a in julgadas)
        cob = st.mean(a["cobertura_fatos"] for a in julgadas)
        contra = sum(any(f["status"] == "contradito" for f in a["fatos"]) or bool(a["erros_extras"]) for a in julgadas)
        fid = [a["fidelidade"] for a in julgadas if a.get("fidelidade") is not None]
        print(f"  [juiz] corretas entre as respondidas: {pct(corretas, len(julgadas))}; cobertura média dos fatos {cob:.2f}")
        print(f"  [juiz] corretas entre todas com resposta: {pct(corretas, len(com))}")
        print(f"  [juiz] com algo contradito: {pct(contra, len(julgadas))}"
              + (f"; fidelidade média {st.mean(fid):.2f}" if fid else ""))
        gasto = sum(config.custo_usd(config.MODELO_AVALIADOR, a["tokens_entrada"], a["tokens_saida"]) or 0
                    for a in av.values())
        print(f"  [juiz] custo: US$ {gasto:.3f}")
