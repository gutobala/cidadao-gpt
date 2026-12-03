"""Executa os braços do experimento sobre o conjunto de perguntas.

Cada braço (condição × reescrita × variante da C1) responde a cada pergunta uma
única vez: as respostas vão para `resultados/<execucao>/respostas.jsonl`, e uma
nova chamada pula o que já foi feito (dá para interromper e retomar).

C3, C4-base e C4 rodam sem limiar de abstenção (limiar 0), guardando as
confianças; o limiar é calibrado na validação e aplicado na análise.

Uso:
    python -m cidadaogpt.experimento --execucao principal --bracos C1:cot C2 C2-sem C3 C3-sem C4-base C4
    python -m cidadaogpt.experimento --execucao custo --bracos C1 C2 C3 --limite 20 --teste-custo
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.avaliacao.metricas import ler_jsonl
from cidadaogpt.geracao import VARIANTES_C1
from cidadaogpt.pipeline import CONDICOES, Assistente, versao_codigo

TODOS = ["C1:zero-shot", "C1:few-shot", "C1:cot", "C2", "C2-sem", "C3", "C3-sem", "C4-base", "C4"]


def interpretar_braco(texto: str) -> dict:
    """'C1:cot' -> C1 com CoT; 'C3-sem' -> C3 sem reescrita."""
    if texto.startswith("C1"):
        variante = texto.split(":", 1)[1] if ":" in texto else "zero-shot"
        if variante not in VARIANTES_C1:
            raise ValueError(f"Variante da C1 inválida: {variante}")
        return {"condicao": "C1", "reescrita": False, "variante_c1": variante}
    reescrita = not texto.endswith("-sem")
    condicao = texto.removesuffix("-sem")
    if condicao not in CONDICOES:
        raise ValueError(f"Braço inválido: {texto}. Opções: {', '.join(TODOS)}")
    return {"condicao": condicao, "reescrita": reescrita, "variante_c1": None}


def chave(reg: dict) -> tuple:
    return (reg.get("pergunta_id"), reg["condicao"], bool(reg.get("reescrita")), reg.get("variante_c1"))


def manifesto(pasta: Path, args, n_perguntas: int) -> None:
    caminho = pasta / "manifesto.json"
    anterior = json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {"rodadas": []}
    anterior["rodadas"].append({
        "data": dt.datetime.now().isoformat(timespec="seconds"), "bracos": args.bracos,
        "perguntas": str(args.perguntas.name), "particao": args.particao, "n_perguntas": n_perguntas,
        "modelo_gerador": config.MODELO_GERADOR, "modelo_aberto": config.MODELO_ABERTO,
        "embedding": config.EMBEDDING, "reranker": config.USAR_RERANKER, "snapshot": config.snapshot().name,
        "versao_codigo": versao_codigo(),
    })
    caminho.write_text(json.dumps(anterior, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execucao", required=True, help="nome da pasta em resultados/")
    parser.add_argument("--bracos", nargs="+", default=TODOS)
    parser.add_argument("--perguntas", type=Path, default=config.PERGUNTAS)
    parser.add_argument("--particao", default=None, help="validacao ou teste; vazio = todas")
    parser.add_argument("--limite", type=int, default=None, help="só as N primeiras perguntas")
    parser.add_argument("--teste-custo", action="store_true", help="mostra tokens e custo por braço ao final")
    args = parser.parse_args()

    perguntas = ler_jsonl(args.perguntas)
    if args.particao:
        perguntas = [p for p in perguntas if p.get("particao") == args.particao]
    if args.limite:
        perguntas = perguntas[:args.limite]
    bracos = [interpretar_braco(b) for b in args.bracos]

    pasta = config.DIR_RESULTADOS / args.execucao
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "respostas.jsonl"
    feitos = {chave(r) for r in ler_jsonl(arquivo) if not r.get("erro")}
    manifesto(pasta, args, len(perguntas))

    assistente = Assistente(limiar_recuperacao=0.0, limiar_verificacao=0.0)
    total = len(perguntas) * len(bracos)
    feitos_agora = 0
    with arquivo.open("a", encoding="utf-8") as saida:
        for b in bracos:
            for p in perguntas:
                k = (p["id"], b["condicao"], b["reescrita"] and b["condicao"] != "C1", b["variante_c1"])
                if k in feitos:
                    continue
                reg = assistente.responder(p["pergunta"], b["condicao"], reescrita=b["reescrita"],
                                           variante_c1=b["variante_c1"] or "zero-shot",
                                           pergunta_id=p["id"], estrato=p.get("estrato"))
                saida.write(json.dumps(reg.json(), ensure_ascii=False) + "\n")
                saida.flush()
                feitos_agora += 1
                situacao = "ERRO " + reg.erro if reg.erro else ("respondeu" if reg.respondeu else "absteve-se")
                print(f"[{feitos_agora}/{total}] {b['condicao']}{'' if b['reescrita'] else ' sem reescrita'} "
                      f"{p['id']}: {situacao} ({reg.latencia_s:.1f}s)", flush=True)

    if args.teste_custo:
        imprimir_custo(ler_jsonl(arquivo))


def imprimir_custo(registros: list[dict]) -> None:
    from collections import defaultdict

    from cidadaogpt.avaliacao.metricas import braco

    por_braco: dict[str, dict] = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    contagem: dict[str, int] = defaultdict(int)
    for r in registros:
        contagem[braco(r)] += 1
        for c in r.get("chamadas", []):
            t = por_braco[braco(r)][c["modelo"]]
            t[0] += c["tokens_entrada"]
            t[1] += c["tokens_saida"]
            t[2] += 1
    print("\nTokens por pergunta (média):")
    for nome, modelos in por_braco.items():
        n = contagem[nome]
        for modelo, (te, ts, nc) in modelos.items():
            custo = config.custo_usd(modelo, te / n, ts / n)
            if modelo.startswith(config.MODELO_ABERTO):
                texto_custo = "modelo local, sem custo de API"
            elif custo is None:
                texto_custo = "preço não informado em precos.json"
            else:
                texto_custo = f"US$ {custo:.5f}"
            print(f"  {nome:<18} {modelo:<40} entrada {te / n:8.0f}  saída {ts / n:7.0f}  "
                  f"chamadas {nc / n:4.1f}  -> {texto_custo}")


if __name__ == "__main__":
    main()
