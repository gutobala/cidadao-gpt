"""Avaliação humana de clareza, C4 × C4-base (métrica complementar da H3).

A H3 é decidida pelo Flesch (hipoteses.h3). Esta comparação é descritiva: uma
pessoa lê a pergunta e as duas respostas, sem saber de qual condição vem cada uma,
e diz qual um cidadão comum entenderia melhor.

Amostra: partição de teste, perguntas com resposta, em que C4 e C4-base responderam
(sem erro). Uma versão por pergunta-base, com os estratos alternados, sorteio fixo.
A ordem A/B é sorteada em cada linha e a chave fica num arquivo à parte.

Uso:
    python -m cidadaogpt.avaliacao.clareza --execucao principal --exportar 30
    python -m cidadaogpt.avaliacao.clareza --execucao principal --resultado clareza_anotar_validada.csv --anotador gustavo
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path

from scipy import stats

from cidadaogpt import config
from cidadaogpt.avaliacao.metricas import ler_jsonl

BRACOS = ("C4-base", "C4")
COLUNA_ESCOLHA = "mais clara (A, B ou empate)"
CAMPOS = ["item", "pergunta", "resposta A", "resposta B", COLUNA_ESCOLHA, "observacao"]
CAMPOS_CHAVE = ["item", "pergunta_id", "condicao_A", "registro_A", "condicao_B", "registro_B"]
ESTRATOS = ("formal", "informal", "ruido")


def pares_candidatos(respostas: list[dict], perguntas: list[dict]) -> list[tuple[dict, dict, dict]]:
    """(pergunta, resposta C4-base, resposta C4) de cada pergunta de teste com resposta que as duas responderam."""
    por_id = {p["id"]: p for p in perguntas}
    por_pergunta: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in respostas:
        if r.get("condicao") in BRACOS and r.get("respondeu") and not r.get("erro"):
            por_pergunta[r["pergunta_id"]].setdefault(r["condicao"], r)
    pares = []
    for pid, rs in sorted(por_pergunta.items()):
        p = por_id.get(pid)
        if p and p.get("particao") == "teste" and p.get("tem_resposta") and all(b in rs for b in BRACOS):
            pares.append((p, rs["C4-base"], rs["C4"]))
    return pares


def sortear(pares: list[tuple[dict, dict, dict]], n: int, semente: int = config.SEMENTE) -> list[tuple[dict, dict, dict]]:
    """Até n pares, no máximo um por pergunta-base, alternando os estratos."""
    rng = random.Random(semente)
    por_estrato: dict[str, list] = defaultdict(list)
    for par in pares:
        por_estrato[par[0].get("estrato")].append(par)
    for lista in por_estrato.values():
        rng.shuffle(lista)
    ordem = [e for e in ESTRATOS if e in por_estrato] + sorted(e for e in por_estrato if e not in ESTRATOS)
    escolhidos, bases, i = [], set(), 0
    while len(escolhidos) < n and any(por_estrato[e] for e in ordem):
        lista = por_estrato[ordem[i % len(ordem)]]
        while lista:
            par = lista.pop()
            if par[0].get("base_id", par[0]["id"]) not in bases:
                bases.add(par[0].get("base_id", par[0]["id"]))
                escolhidos.append(par)
                break
        i += 1
    rng.shuffle(escolhidos)
    return escolhidos


def exportar(pasta: Path, perguntas: list[dict], n: int, semente: int = config.SEMENTE) -> tuple[Path, Path]:
    """Grava a planilha às cegas e a chave (que o anotador não deve abrir)."""
    pares = sortear(pares_candidatos(ler_jsonl(pasta / "respostas.jsonl"), perguntas), n, semente)
    rng = random.Random(semente + 1)
    planilha, chave = pasta / "clareza_anotar.csv", pasta / "clareza_chave.csv"
    with planilha.open("w", encoding="utf-8-sig", newline="") as f1, \
         chave.open("w", encoding="utf-8-sig", newline="") as f2:
        w1, w2 = csv.writer(f1, delimiter=";"), csv.writer(f2, delimiter=";")
        w1.writerow(CAMPOS)
        w2.writerow(CAMPOS_CHAVE)
        for i, (p, base, c4) in enumerate(pares, 1):
            a, b = (base, c4) if rng.random() < 0.5 else (c4, base)
            item = f"Q{i:02d}"  # código com letra: o Excel não transforma em número
            w1.writerow([item, p["pergunta"], a["resposta"], b["resposta"], "", ""])
            w2.writerow([item, p["id"], a["condicao"], a["id"], b["condicao"], b["id"]])
    return planilha, chave


def _ler_csv(caminho: Path) -> list[dict]:
    with caminho.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def _escolha(valor: str) -> str | None:
    v = (valor or "").strip().lower()
    if v in ("a", "b"):
        return v.upper()
    if v.startswith("emp") or v in ("e", "="):
        return "empate"
    return None


def resultado(anotada: Path, chave: Path, anotador: str) -> dict:
    """Quantas vezes cada condição foi a mais clara. O p é do teste do sinal (binomial
    bilateral, empates fora): sob a hipótese de que tanto faz, C4 e C4-base ganham na mesma proporção."""
    por_item = {l["item"]: l for l in _ler_csv(chave)}
    contagem = {"C4": 0, "C4-base": 0, "empate": 0, "sem_resposta": 0}
    itens = []
    for l in _ler_csv(anotada):
        k = por_item.get(l["item"])
        if k is None:
            continue
        e = _escolha(l.get(COLUNA_ESCOLHA, ""))
        vencedor = {"A": k["condicao_A"], "B": k["condicao_B"]}.get(e, e) if e else "sem_resposta"
        contagem[vencedor] += 1
        itens.append({"item": l["item"], "pergunta_id": k["pergunta_id"], "mais_clara": vencedor,
                      "observacao": l.get("observacao", "")})
    decididos = contagem["C4"] + contagem["C4-base"]
    teste = stats.binomtest(contagem["C4"], decididos) if decididos else None
    ic = teste.proportion_ci(0.95, "exact") if teste else None
    return {"anotador": anotador, "comparacao": "C4 × C4-base (descritiva, complementa o Flesch da H3)",
            "contagem": contagem, "n_decididos": decididos,
            "proporcao_c4": contagem["C4"] / decididos if decididos else None,
            "ic_inf": float(ic.low) if ic else None, "ic_sup": float(ic.high) if ic else None,
            "teste": "sinal (binomial bilateral, empates fora); IC exato de Clopper-Pearson",
            "p": float(teste.pvalue) if teste else None, "itens": itens}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execucao", required=True)
    parser.add_argument("--perguntas", type=Path, default=config.PERGUNTAS)
    parser.add_argument("--exportar", type=int, default=None, metavar="N")
    parser.add_argument("--resultado", type=Path, default=None, metavar="CSV")
    parser.add_argument("--anotador", default=None)
    args = parser.parse_args()
    pasta = config.DIR_RESULTADOS / args.execucao
    if args.exportar:
        planilha, chave = exportar(pasta, ler_jsonl(args.perguntas), args.exportar)
        print(f"Planilha: {planilha}\nChave (não abrir antes de anotar): {chave}")
    elif args.resultado:
        if not args.anotador:
            parser.error("--anotador é obrigatório com --resultado")
        r = resultado(args.resultado, pasta / "clareza_chave.csv", args.anotador)
        destino = pasta / f"clareza_{args.anotador}.json"
        destino.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({k: v for k, v in r.items() if k != "itens"}, ensure_ascii=False, indent=2))
        print(f"Gravado em {destino}")
    else:
        parser.error("use --exportar N ou --resultado CSV")


if __name__ == "__main__":
    main()
