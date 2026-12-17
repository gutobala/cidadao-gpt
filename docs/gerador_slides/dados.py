"""Dados da apresentação de 19/12, lidos dos arquivos de resultado do repositório.

Cada número que vai para um slide sai daqui e é conferido (assert) contra o valor
do documento de estudo v3 (docs/CidadaoGPT-Seguro_do_inicio_ao_fim_v3.docx).
Usado por apresentacao.py, que acha o pacote cidadaogpt sozinho.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.avaliacao import metricas
from cidadaogpt.avaliacao.metricas import ler_jsonl
from cidadaogpt.trechos import carregar_servicos

RES = config.DIR_RESULTADOS
PRINCIPAL = RES / "principal"


def pct(x: float, casas: int = 1) -> float:
    return round(100 * x, casas)


def carregar() -> dict:
    d: dict = {}
    analise = json.loads((PRINCIPAL / "analise.json").read_text(encoding="utf-8"))
    d["analise"] = analise

    # ---------------------------------------------------------------- por condição (teste)
    por_braco = {m["braco"]: m for m in analise["metricas_por_braco"]}
    d["braco"] = por_braco
    # "Acerto (264 com resposta)" do documento = campo `correcao`
    esperado = {"C1 (cot)": (27.3, 68.0, 90.9, 0.41), "C2": (68.9, 24.3, 93.2, 0.87),
                "C2 sem reescrita": (63.6, 24.6, 90.9, 0.87), "C3": (57.6, 19.7, 80.7, 0.89),
                "C3 sem reescrita": (47.3, 19.1, 68.6, 0.89), "C4-base": (27.7, 24.0, 55.3, 0.74),
                "C4": (34.1, 21.3, 58.7, 0.88)}
    for b, (acerto, erradas, cobertura, fid) in esperado.items():
        m = por_braco[b]
        assert pct(m["correcao"]) == acerto, (b, m["correcao"])
        assert pct(m["incorretas"]) == erradas, (b, m["incorretas"])
        assert pct(m["cobertura"]) == cobertura, (b, m["cobertura"])
        assert round(m["fidelidade"], 2) == fid, (b, m["fidelidade"])

    # ---------------------------------------------------------------- por estrato (H4)
    est = {(m["braco"], m["estrato"]): m for m in analise["metricas_por_estrato"]}
    d["estrato"] = {(b, e): pct(est[(b, e)]["correcao"]) for (b, e) in est}

    # ---------------------------------------------------------------- origem das perguntas
    d["origem"] = {(m["braco"], m["origem"]): pct(m["correcao"]) for m in analise["metricas_por_origem"]}

    # ---------------------------------------------------------------- hipóteses
    h = analise["hipoteses"]
    d["hip"] = h
    assert round(h["H3"]["flesch_a"], 1) == 63.2 and round(h["H3"]["flesch_b"], 1) == 60.9
    assert round(h["H3"]["p"], 2) == 0.11

    # ---------------------------------------------------------------- avaliador
    av = analise["avaliador"]
    d["kappa"] = av.get("kappa_medio")
    assert round(d["kappa"], 2) == 0.66, d["kappa"]

    # ---------------------------------------------------------------- sem autocorreção (exploratória)
    s = json.loads((PRINCIPAL / "sem_autocorrecao.json").read_text(encoding="utf-8"))
    sa = {x["braco"]: x for x in s["metricas"]}
    d["sem_auto"] = sa
    assert pct(sa["C4 sem autocorreção"]["correcao"]) == 44.3
    assert pct(sa["C4 sem autocorreção"]["incorretas"]) == 26.5

    # ---------------------------------------------------------------- destino das 264 com resposta
    perg = ler_jsonl(config.PERGUNTAS)
    lim = analise["escolhas_validacao"]["limiar"]
    d["limiar"] = lim
    resp = ler_jsonl(PRINCIPAL / "respostas.jsonl")
    avs = ler_jsonl(PRINCIPAL / "avaliacoes.jsonl")
    orig = [r for r in resp if r.get("condicao") in ("C3", "C4", "C4-base") and r.get("reescrita", True)]
    df = metricas.aplicar_limiar(metricas.tabela(orig, avs, perg), lim["recuperacao"], lim["verificacao"])
    porid = {r["id"]: r for r in orig}
    destino = {}
    for b in ("C3", "C4", "C4-base"):
        sub = df[(df.braco == b) & df.tem_resposta]
        c = Counter()
        for _, x in sub.iterrows():
            r = porid[x.registro_id]
            if x.respondeu:
                c["certa" if x.acerto else "errada"] += 1
            elif x.respondeu_modelo:
                c["limiar"] += 1
            elif r.get("revisada") and not r.get("erro"):
                c["recusa_revisao"] += 1
            else:
                c["rascunho_ou_erro"] += 1
        destino[b] = dict(c)
    assert destino["C3"] == {"certa": 152, "errada": 61, "recusa_revisao": 3, "limiar": 32, "rascunho_ou_erro": 16}, destino["C3"]
    assert destino["C4"] == {"certa": 90, "errada": 65, "recusa_revisao": 70, "limiar": 21, "rascunho_ou_erro": 18}, destino["C4"]
    assert destino["C4-base"] == {"certa": 73, "errada": 73, "recusa_revisao": 66, "limiar": 42, "rascunho_ou_erro": 10}, destino["C4-base"]
    d["destino"] = destino

    # ---------------------------------------------------------------- busca (validação, 60 com resposta)
    busca = json.loads((RES / "busca" / "validacao_sem-palavras-chave.json").read_text(encoding="utf-8"))
    linhas = {l["buscador"]: l["metricas"]["total"] for l in busca["linhas"]}
    d["busca"] = [
        ("BM25 (palavras)", linhas["BM25"]["recall@1"]),
        ("BGE-M3", linhas["bge-m3"]["recall@1"]),
        ("Qwen3-Emb. 0,6B", linhas["qwen3-0.6b + instrução"]["recall@1"]),
        ("Qwen3-Emb. 4B", linhas["qwen3-4b + instrução"]["recall@1"]),
        ("Híbrida (BM25 + 4B)", linhas["híbrida qwen3-4b + instrução"]["recall@1"]),
    ]
    assert [round(100 * v) for _, v in d["busca"]] == [37, 55, 52, 77, 62], d["busca"]
    d["busca_sem_instrucao"] = {"qwen3-4b": linhas["qwen3-4b"]["recall@1"], "bge-m3 + instrução": linhas["bge-m3 + instrução"]["recall@1"]}
    dist = json.loads((RES / "busca" / "validacao_distratores.json").read_text(encoding="utf-8"))
    d["busca_distratores"] = {l["buscador"]: l["metricas"]["total"]["recall@1"] for l in dist["linhas"]}["qwen3-4b + instrução"]
    assert round(100 * d["busca_distratores"]) == 75

    # ---------------------------------------------------------------- treino
    t = json.loads((config.RAIZ / "modelos" / "qlora" / "treino.json").read_text(encoding="utf-8"))
    d["treino"] = t
    assert t["n_treino"] == 1482 and t["n_validacao"] == 79

    # ---------------------------------------------------------------- nomes dos serviços
    servicos = carregar_servicos(config.snapshot())
    d["nome"] = {str(s["id"]).rsplit("/", 1)[-1]: s["nome"] for s in servicos}
    assert d["nome"]["22171"] == "Consultar Descontos de Entidades Associativas"

    # ---------------------------------------------------------------- rastro da gpt50 com ruído, C3 do teste
    r = next(x for x in resp if x["pergunta_id"] == "gpt50-ruido" and x["condicao"] == "C3" and x["reescrita"])
    d["rastro"] = r
    assert round(r["conf_recuperacao"], 2) == 0.78 and r["conf_verificacao"] == 1.0 and not r["revisada"]

    # ---------------------------------------------------------------- demo gravada (13/12)
    demo = json.loads((RES / "demo" / "c3_x_gpt-4.1-mini_2026-12-13.json").read_text(encoding="utf-8"))
    d["demo"] = {x["id"]: x for x in demo}
    return d


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    d = carregar()
    print("destino", d["destino"])
    print("busca", [(n, round(v, 3)) for n, v in d["busca"]])
    for (b, e), v in sorted(d["estrato"].items()):
        if b in ("C3", "C3 sem reescrita", "C2", "C2 sem reescrita"):
            print("estrato", b, e, v)
    for (b, o), v in sorted(d["origem"].items()):
        print("origem", b, o, v)
    h = d["hip"]
    for k in ("H1", "H2", "H3", "H4", "C4xC3"):
        print(k, {a: b for a, b in h[k].items() if not isinstance(b, (dict, list))})
    r = d["rastro"]
    print("RASTRO pergunta:", r["pergunta_mascarada"])
    print("  reescrita:", r["pergunta_reescrita"])
    print("  consultas:", len(r["consultas"]), r["consultas"])
    vistos = []
    for x in r["recuperados"]:
        sid = x.get("servico_id")
        if sid not in vistos:
            vistos.append(sid)
    print("  servicos na ordem:", [(s, d["nome"].get(str(s))) for s in vistos[:5]])
    print("  entrega:", r.get("entrega"))
    print("  conf:", r["conf_recuperacao"], r["conf_verificacao"], "lat", r["latencia_s"])
    for c in r["verificacao"]["checagens"]:
        print("  CHK", json.dumps(c, ensure_ascii=False)[:300])
    print("  resposta:", r["resposta"])
    print("  mensagem:", (r.get("mensagem") or "")[:800])
    print("  chamadas:", json.dumps(r.get("chamadas"), ensure_ascii=False)[:800])
    print("treino perdas", d["treino"]["perda_treino_por_epoca"], d["treino"]["perda_validacao"])
    print("kappa", d["kappa"])
    print("custo total", d["analise"].get("custo_total_usd"))
    print("dados", json.dumps(d["analise"]["dados"], ensure_ascii=False)[:600])
    print("corpus", json.dumps(d["analise"]["corpus"], ensure_ascii=False)[:400])
