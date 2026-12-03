"""Gera os pares de ajuste fino (seção 4): 5 a 10 perguntas por serviço, com respostas em
linguagem simples escritas a partir da ficha, no mesmo formato JSON da geração da C3.

ANTES DE RODAR COM O GPT: a equipe confere se os termos de uso da OpenAI permitem usar as
saídas para treinar outro modelo. Se não permitirem, use --local com um modelo aberto maior.

Também cria ~10% de exemplos negativos (trechos de outro serviço, "responde": false),
para o modelo aprender a dizer que não encontrou. Pares parecidos com perguntas do
conjunto de teste são descartados (sobreposição de palavras ≥ 0,5).

Uso:
    python -m cidadaogpt.ajuste.gerar_pares --por-servico 7
    python -m cidadaogpt.ajuste.gerar_pares --local Qwen/Qwen3-14B --por-servico 7
    python -m cidadaogpt.ajuste.gerar_pares --amostra-revisao 100      # CSV para a equipe revisar
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.busca import tokenizar
from cidadaogpt.geracao import PERSONA
from cidadaogpt.llm import LocalLLM, OpenAILLM, esquema_estrito

DIR_AJUSTE = config.RAIZ / "data" / "ajuste"
PARES = DIR_AJUSTE / "pares.jsonl"

INSTRUCOES = PERSONA + """

Você vai preparar exemplos de treino. A partir da ficha de um serviço, escreva {n} perguntas diferentes que
cidadãos fariam (varie o registro: formal, informal, com dúvidas sobre documentos, prazos, custos, canais,
quem tem direito) e, para cada uma, a resposta ideal em linguagem simples, usando SOMENTE a ficha.
Se a ficha não responde a uma parte da dúvida, diga isso na resposta."""

ESQUEMA = esquema_estrito({"pares": {"type": "array", "items": esquema_estrito({
    "pergunta": {"type": "string"}, "resposta": {"type": "string"}})}})


def sobreposicao(a: str, b: str) -> float:
    ta, tb = set(tokenizar(a)), set(tokenizar(b))
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def main() -> None:
    from cidadaogpt.avaliacao.metricas import ler_jsonl
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--por-servico", type=int, default=7)
    parser.add_argument("--local", default=None, help="modelo aberto para gerar os pares (em vez do GPT)")
    parser.add_argument("--amostra-revisao", type=int, default=None, metavar="N")
    args = parser.parse_args()
    DIR_AJUSTE.mkdir(parents=True, exist_ok=True)

    if args.amostra_revisao:
        pares = ler_jsonl(PARES)
        amostra = random.Random(config.SEMENTE).sample(pares, min(args.amostra_revisao, len(pares)))
        destino = DIR_AJUSTE / "amostra_revisao.csv"
        with destino.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["id", "servico_id", "pergunta", "resposta", "aprovado (s/n)", "observacao"])
            for p in amostra:
                w.writerow([p["id"], p["servico_id"], p["pergunta"], p["resposta"], "", ""])
        print(f"Amostra para revisão em {destino}")
        return

    llm = LocalLLM(args.local) if args.local else OpenAILLM(config.MODELO_GERADOR, temperatura=0.7)
    trechos = gerar_trechos(carregar_servicos(config.snapshot()))
    por_servico = defaultdict(list)
    for t in trechos:
        por_servico[t["servico_id"]].append(t)
    teste = [p["pergunta"] for p in ler_jsonl(config.PERGUNTAS) if p.get("particao") == "teste"]
    feitos = {p["servico_id"] for p in ler_jsonl(PARES)}
    rng = random.Random(config.SEMENTE)
    descartados = 0
    with PARES.open("a", encoding="utf-8") as saida:
        for i, sid in enumerate(sorted(por_servico), 1):
            if sid in feitos:
                continue
            ficha = "\n\n".join(t["texto"] for t in por_servico[sid])
            dados = llm.gerar(INSTRUCOES.format(n=args.por_servico), f"Ficha do serviço {sid}:\n{ficha}",
                              esquema=ESQUEMA, max_tokens=6000).json()
            for j, par in enumerate(dados.get("pares", [])):
                if any(sobreposicao(par["pergunta"], q) >= 0.5 for q in teste):
                    descartados += 1
                    continue
                registro = {"id": f"{sid}-{j}", "servico_id": sid, "pergunta": par["pergunta"],
                            "resposta": par["resposta"], "responde": True, "gerador": llm.nome}
                saida.write(json.dumps(registro, ensure_ascii=False) + "\n")
                if rng.random() < 0.10:  # negativo: mesma pergunta, ficha de outro serviço
                    outro = rng.choice([s for s in por_servico if s != sid])
                    saida.write(json.dumps({**registro, "id": f"{sid}-{j}-neg", "servico_id": outro,
                                            "servico_da_pergunta": sid, "responde": False,
                                            "resposta": "Não encontrei essa informação nas Cartas de Serviços "
                                                        "consultadas."}, ensure_ascii=False) + "\n")
            saida.flush()
            print(f"[{i}/{len(por_servico)}] {sid}: {len(dados.get('pares', []))} pares", flush=True)
    print(f"Pares em {PARES}; {descartados} descartados por semelhança com o teste.")


if __name__ == "__main__":
    main()
