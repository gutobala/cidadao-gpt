"""Roda o LLM avaliador sobre as respostas de uma execução.

Grava `resultados/<execucao>/avaliacoes.jsonl` (uma linha por resposta) e
retoma de onde parou. Também exporta e importa a amostra para anotação
humana, usada para validar o avaliador (κ de Cohen).

Uso:
    python -m cidadaogpt.avaliar --execucao principal
    python -m cidadaogpt.avaliar --execucao principal --exportar-amostra 50   # CSV para os anotadores
    python -m cidadaogpt.avaliar --execucao principal --importar-anotacoes anotacoes_ana.csv --anotador ana
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.avaliacao.juiz import avaliar
from cidadaogpt.avaliacao.metricas import ler_jsonl
from cidadaogpt.llm import OpenAILLM


def trechos_por_servico() -> dict[str, list[dict]]:
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    mapa: dict[str, list[dict]] = defaultdict(list)
    for t in gerar_trechos(carregar_servicos(config.snapshot())):
        mapa[t["servico_id"]].append(t)
    return mapa


def rodar_avaliador(pasta: Path, perguntas: list[dict]) -> None:
    respostas = ler_jsonl(pasta / "respostas.jsonl")
    arquivo = pasta / "avaliacoes.jsonl"
    feitas = {a["registro_id"] for a in ler_jsonl(arquivo)}
    por_id = {p["id"]: p for p in perguntas}
    juiz = OpenAILLM(config.MODELO_AVALIADOR)
    if config.MODELO_AVALIADOR == config.MODELO_GERADOR:
        print("Atenção: o avaliador é o mesmo modelo do gerador; a proposta pede um modelo diferente.")
    fonte = trechos_por_servico()
    pendentes = [r for r in respostas if r["id"] not in feitas and r.get("pergunta_id") in por_id and not r.get("erro")]
    with arquivo.open("a", encoding="utf-8") as saida:
        for i, r in enumerate(pendentes, 1):
            a = avaliar(juiz, r, por_id[r["pergunta_id"]], fonte)
            saida.write(json.dumps(a.json(), ensure_ascii=False) + "\n")
            saida.flush()
            print(f"[{i}/{len(pendentes)}] {r['condicao']} {r['pergunta_id']}: correta={a.correta} "
                  f"fidelidade={a.fidelidade}", flush=True)


CAMPOS_ANOTACAO = ["registro_id", "pergunta", "fatos_do_gabarito", "resposta", "correta (s/n)", "observacao"]


def exportar_amostra(pasta: Path, perguntas: list[dict], n: int) -> Path:
    """Amostra estratificada por braço, só com respostas dadas a perguntas com resposta na base.
    O veredito do avaliador NÃO vai no CSV (anotação às cegas)."""
    por_id = {p["id"]: p for p in perguntas}
    candidatos = [r for r in ler_jsonl(pasta / "respostas.jsonl")
                  if r.get("respondeu") and por_id.get(r.get("pergunta_id"), {}).get("tem_resposta", False)]
    rng = random.Random(config.SEMENTE)
    rng.shuffle(candidatos)
    por_braco: dict[str, list] = defaultdict(list)
    for r in candidatos:
        por_braco[r["condicao"]].append(r)
    amostra, i = [], 0
    while len(amostra) < n and any(por_braco.values()):
        chave = list(por_braco)[i % len(por_braco)]
        if por_braco[chave]:
            amostra.append(por_braco[chave].pop())
        i += 1
    destino = pasta / "amostra_anotacao.csv"
    with destino.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(CAMPOS_ANOTACAO)
        for r in amostra:
            p = por_id[r["pergunta_id"]]
            w.writerow([r["id"], p["pergunta"], " | ".join(p.get("fatos", [])), r["resposta"], "", ""])
    return destino


def importar_anotacoes(csv_path: Path, anotador: str) -> int:
    linhas = []
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            valor = (row.get("correta (s/n)") or "").strip().lower()
            if valor not in ("s", "n", "sim", "não", "nao"):
                continue
            linhas.append({"registro_id": row["registro_id"], "anotador": anotador,
                           "correta": valor.startswith("s"), "observacao": row.get("observacao", "")})
    with config.ANOTACOES_HUMANAS.open("a", encoding="utf-8") as saida:
        for l in linhas:
            saida.write(json.dumps(l, ensure_ascii=False) + "\n")
    return len(linhas)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execucao", required=True)
    parser.add_argument("--perguntas", type=Path, default=config.PERGUNTAS)
    parser.add_argument("--exportar-amostra", type=int, default=None, metavar="N")
    parser.add_argument("--importar-anotacoes", type=Path, default=None, metavar="CSV")
    parser.add_argument("--anotador", default=None)
    args = parser.parse_args()

    pasta = config.DIR_RESULTADOS / args.execucao
    perguntas = ler_jsonl(args.perguntas)
    if args.exportar_amostra:
        print(f"Amostra gravada em {exportar_amostra(pasta, perguntas, args.exportar_amostra)}")
    elif args.importar_anotacoes:
        if not args.anotador:
            parser.error("--anotador é obrigatório com --importar-anotacoes")
        n = importar_anotacoes(args.importar_anotacoes, args.anotador)
        print(f"{n} anotações de {args.anotador} acrescentadas a {config.ANOTACOES_HUMANAS}")
    else:
        rodar_avaliador(pasta, perguntas)


if __name__ == "__main__":
    main()
