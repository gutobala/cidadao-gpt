r"""Mede o tempo de um modelo aberto local (NF4) gerando pares de treino em 5 serviços.

Gera pares em 5 serviços sorteados, com as mesmas instruções, esquema e max_tokens do gerar_pares,
e grava só o resultado da medição em data/ajuste/medicao_<modelo>.json:
não toca em data/ajuste/pares.jsonl.

Uso (de dentro de cidadaogpt-seguro/):
    .venv\Scripts\python.exe -m cidadaogpt.ajuste.medir_geracao [Qwen/Qwen3-14B]

"""
import json
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
from cidadaogpt import config
from cidadaogpt.ajuste.gerar_pares import ESQUEMA, INSTRUCOES
from cidadaogpt.llm import LocalLLM
from cidadaogpt.trechos import carregar_servicos, gerar_trechos

MODELO = sys.argv[1] if len(sys.argv) > 1 else "Qwen/Qwen3-14B"
SAIDA = Path(sys.argv[2]) if len(sys.argv) > 2 else config.RAIZ / "data" / "ajuste" / f"medicao_{MODELO.split('/')[-1]}.json"
POR_SERVICO = 7

trechos = gerar_trechos(carregar_servicos(config.snapshot()))
por_servico = defaultdict(list)
for t in trechos:
    por_servico[t["servico_id"]].append(t)
amostra = random.Random(config.SEMENTE).sample(sorted(por_servico), 5)

llm = LocalLLM(MODELO)
SAIDA.parent.mkdir(parents=True, exist_ok=True)
t0 = time.perf_counter()
llm._carregar()
carga = time.perf_counter() - t0
print(f"Carga do modelo: {carga:.0f} s", flush=True)

import torch
resultados = []
for sid in amostra:
    ficha = "\n\n".join(t["texto"] for t in por_servico[sid])
    s = llm.gerar(INSTRUCOES.format(n=POR_SERVICO), f"Ficha do serviço {sid}:\n{ficha}",
                  esquema=ESQUEMA, max_tokens=6000)
    try:
        pares = s.json().get("pares", [])
        ok = True
    except Exception as e:  # JSON inválido também é resultado
        pares, ok = [], False
    r = {"servico_id": sid, "caracteres_ficha": len(ficha), "tokens_entrada": s.tokens_entrada,
         "tokens_saida": s.tokens_saida, "latencia_s": round(s.latencia_s, 1),
         "tokens_por_s": round(s.tokens_saida / s.latencia_s, 1), "json_valido": ok, "n_pares": len(pares),
         "pares": pares, "texto_bruto": None if ok else s.texto}
    resultados.append(r)
    print(f"{sid}: {r['latencia_s']} s, {r['tokens_saida']} tokens ({r['tokens_por_s']}/s), "
          f"{r['n_pares']} pares, JSON {'ok' if ok else 'INVÁLIDO'}", flush=True)

pico = torch.cuda.max_memory_allocated() / 2**30
total = sum(r["latencia_s"] for r in resultados)
media = total / len(resultados)
resumo = {"modelo": llm.nome, "carga_s": round(carga), "pico_vram_gb": round(pico, 2),
          "media_por_servico_s": round(media, 1),
          "estimativa_203_servicos_h": round(media * 203 / 3600, 1), "resultados": resultados}
SAIDA.write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"Pico de VRAM: {pico:.1f} GB; média {media:.0f} s por serviço; "
      f"estimativa para 203 serviços: {media * 203 / 3600:.1f} h")
