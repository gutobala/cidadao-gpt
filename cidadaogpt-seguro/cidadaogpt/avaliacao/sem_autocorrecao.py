"""Análise exploratória (pós-hoc, definida em 13/12): C4 e C4-base sem autocorreção.

Na execução, quando a CoVe acha problema no rascunho, o próprio gerador o revisa
(geracao.revisar), e o modelo local muitas vezes recusa nessa revisão. A variante
entrega o rascunho, sem a revisão; a abstenção fica só no limiar calibrado, aplicado
às confianças do rascunho (as mesmas guardadas no registro). Respostas não revisadas
ficam iguais. Não muda as hipóteses nem a C4 oficial (guia, seção 8).

Os rascunhos são julgados pelo mesmo avaliador e gravados à parte, em
`avaliacoes_sem_autocorrecao.jsonl`; o `avaliacoes.jsonl` da execução não é tocado.

Uso:
    python -m cidadaogpt.avaliacao.sem_autocorrecao --execucao validacao-c4 --julgar --so-revisadas
    python -m cidadaogpt.avaliacao.sem_autocorrecao --execucao principal --julgar --teto-usd 3
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from cidadaogpt import config
from cidadaogpt.avaliacao import hipoteses, metricas
from cidadaogpt.avaliacao.metricas import ler_jsonl

BRACOS = ("C4-base", "C4")
SUFIXO = " sem autocorreção"
ARQUIVO = "avaliacoes_sem_autocorrecao.jsonl"


def variante(r: dict) -> dict:
    """O registro como seria sem a revisão: o rascunho entregue. Só muda os revisados da C4-base e da C4."""
    if r.get("condicao") not in BRACOS or not r.get("revisada"):
        return r
    return {**r, "id": r["id"] + "-rascunho", "resposta": r["rascunho"], "respondeu": True, "revisada": False,
            "motivo_abstencao": None}


def _passa(r: dict, limiar: dict) -> bool:
    return ((r.get("conf_recuperacao") or 0.0) >= limiar["recuperacao"]
            and (r.get("conf_verificacao") or 0.0) >= limiar["verificacao"])


def a_julgar(respostas: list[dict], perguntas: list[dict], limiar: dict, feitos: set[str],
             finais_tambem: bool = False) -> list[dict]:
    """Rascunhos revisados de perguntas com resposta que passam no limiar (os outros viram abstenção
    ou erro sem precisar de julgamento). Com `finais_tambem`, também a versão revisada que respondeu,
    para execuções em que o avaliador não rodou (a validação da C4)."""
    por_id = {p["id"]: p for p in perguntas}
    fila = []
    for r in respostas:
        p = por_id.get(r.get("pergunta_id"))
        if r.get("condicao") not in BRACOS or not r.get("revisada") or r.get("erro") or not p:
            continue
        if not p.get("tem_resposta", True) or not _passa(r, limiar):
            continue
        candidatos = [variante(r)] + ([r] if finais_tambem and r.get("respondeu") else [])
        fila += [c for c in candidatos if c["id"] not in feitos]
    return fila


def julgar(pasta: Path, perguntas: list[dict], limiar: dict, finais_tambem: bool = False,
           teto_usd: float | None = None) -> int:
    from cidadaogpt.avaliacao.juiz import avaliar
    from cidadaogpt.avaliar import trechos_por_servico
    from cidadaogpt.llm import OpenAILLM

    arquivo = pasta / ARQUIVO
    feitos = {a["registro_id"] for a in ler_jsonl(arquivo)} | {a["registro_id"] for a in ler_jsonl(pasta / "avaliacoes.jsonl")}
    fila = a_julgar(ler_jsonl(pasta / "respostas.jsonl"), perguntas, limiar, feitos, finais_tambem)
    por_id = {p["id"]: p for p in perguntas}
    juiz, fonte, gasto = OpenAILLM(config.MODELO_AVALIADOR), trechos_por_servico(), 0.0
    print(f"{len(fila)} respostas a julgar com {juiz.nome}")
    with arquivo.open("a", encoding="utf-8") as saida:
        for i, r in enumerate(fila, 1):
            if teto_usd is not None and gasto >= teto_usd:
                print(f"Teto de US$ {teto_usd:.2f} atingido; faltam {len(fila) - i + 1}. Rode de novo para continuar.")
                return i - 1
            a = avaliar(juiz, r, por_id[r["pergunta_id"]], fonte)
            saida.write(json.dumps(a.json(), ensure_ascii=False) + "\n")
            saida.flush()
            gasto += config.custo_usd(juiz.nome, a.tokens_entrada, a.tokens_saida) or 0.0
            print(f"[{i}/{len(fila)}] {r['condicao']} {r['id']}: correta={a.correta} (US$ {gasto:.3f})", flush=True)
    return len(fila)


def tabela(pasta: Path, perguntas: list[dict], limiar: dict, so_revisadas: bool = False) -> pd.DataFrame:
    """Original e variante de C4-base e C4 (e a C3, se houver), com o limiar aplicado.
    `so_revisadas` restringe às perguntas que o braço revisou: as únicas em que as duas versões diferem."""
    respostas = ler_jsonl(pasta / "respostas.jsonl")
    avaliacoes = ler_jsonl(pasta / "avaliacoes.jsonl") + ler_jsonl(pasta / ARQUIVO)
    originais = [r for r in respostas if r.get("condicao") in BRACOS + ("C3",) and r.get("reescrita", True)]
    df = metricas.tabela(originais, avaliacoes, perguntas)
    dv = metricas.tabela([variante(r) for r in originais if r.get("condicao") in BRACOS], avaliacoes, perguntas)
    dv["braco"] = dv["braco"] + SUFIXO
    df = metricas.aplicar_limiar(pd.concat([df, dv], ignore_index=True), limiar["recuperacao"], limiar["verificacao"])
    if so_revisadas:
        revisadas = {(r["condicao"], r["pergunta_id"]) for r in originais if r.get("revisada")}
        chave = df["braco"].str.replace(SUFIXO, "", regex=False)
        df = df[[(c, p) in revisadas for c, p in zip(chave, df["pergunta_id"])]]
    return df


def comparar(df: pd.DataFrame) -> dict:
    resultado = {}
    for b in BRACOS:
        v = b + SUFIXO
        if not (df["braco"] == v).any():
            continue
        resultado[b] = {
            "correcao": hipoteses._proporcao(df, b, v, "acerto", lambda d: d["tem_resposta"]),
            "incorretas": hipoteses._proporcao(df, b, v, "incorreta"),
        }
    return resultado


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execucao", required=True)
    parser.add_argument("--perguntas", type=Path, default=config.PERGUNTAS)
    parser.add_argument("--analise", default="principal", help="execução de onde vem o limiar calibrado")
    parser.add_argument("--julgar", action="store_true", help="chama o avaliador (pago) nos rascunhos que faltam")
    parser.add_argument("--so-revisadas", action="store_true",
                        help="compara só as respostas revisadas (e julga também a versão revisada)")
    parser.add_argument("--teto-usd", type=float, default=None)
    args = parser.parse_args()

    pasta = config.DIR_RESULTADOS / args.execucao
    perguntas = ler_jsonl(args.perguntas)
    analise = json.loads((config.DIR_RESULTADOS / args.analise / "analise.json").read_text(encoding="utf-8"))
    limiar = analise["escolhas_validacao"]["limiar"]
    if args.julgar:
        julgar(pasta, perguntas, limiar, finais_tambem=args.so_revisadas, teto_usd=args.teto_usd)
    df = tabela(pasta, perguntas, limiar, so_revisadas=args.so_revisadas)
    resumo = metricas.resumo(df, ["braco"])
    resultado = {"execucao": args.execucao, "limiar": {k: limiar[k] for k in ("recuperacao", "verificacao")},
                 "so_revisadas": args.so_revisadas, "estatuto": "análise exploratória pós-hoc (13/12); fora de Holm",
                 "metricas": resumo.to_dict("records"), "comparacoes": comparar(df)}
    destino = pasta / ("sem_autocorrecao_revisadas.json" if args.so_revisadas else "sem_autocorrecao.json")
    destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    colunas = [c for c in ("braco", "n", "correcao", "incorretas", "cobertura", "fidelidade") if c in resumo]
    print(resumo[colunas].to_string(index=False))
    print(f"Gravado em {destino}")


if __name__ == "__main__":
    main()
