"""Análise de uma execução: calibra na validação, testa as hipóteses no teste e grava
`resultados/<execucao>/analise.json`, que alimenta a tela e o relatório.

Passos:
1. escolhe a variante da C1 com maior correção na validação;
2. calibra o limiar de abstenção na validação (curva risco-cobertura da C3) e o
   aplica a C3, C4-base e C4;
3. calcula as métricas por braço e por braço × estrato, na partição de teste;
4. testa H1 a H4 (com Holm-Bonferroni) e a comparação descritiva C4 × C3;
5. valida o avaliador contra as anotações humanas (κ).

Uso:
    python -m cidadaogpt.analisar --execucao principal
    python -m cidadaogpt.analisar --execucao principal --validacao validacao-c3-prompts-v2-fichas

Com `--validacao`, a calibração (e a escolha da C1) usa também os registros da partição de
validação gravados em outras pastas de resultados, com as avaliações de cada uma.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

from cidadaogpt import config
from cidadaogpt.avaliacao import estatistica as est
from cidadaogpt.avaliacao import hipoteses, metricas


def escolher_c1(df_validacao: pd.DataFrame, bracos: list[str]) -> str:
    c1 = [b for b in bracos if b.startswith("C1")]
    if not c1:
        return "C1 (zero-shot)"
    if df_validacao.empty:
        return "C1 (zero-shot)" if "C1 (zero-shot)" in c1 else c1[0]
    d = metricas.aplicar_limiar(df_validacao[df_validacao["braco"].isin(c1) & df_validacao["tem_resposta"]])
    if d.empty:
        return c1[0]
    return d.groupby("braco")["acerto"].mean().idxmax()


def validar_avaliador(avaliacoes: list[dict]) -> dict:
    humanas = metricas.ler_jsonl(config.ANOTACOES_HUMANAS)
    if not humanas:
        return {"disponivel": False}
    juiz = {a["registro_id"]: a["correta"] for a in avaliacoes if a.get("correta") is not None}
    por_registro: dict[str, dict[str, bool]] = defaultdict(dict)
    for h in humanas:
        por_registro[h["registro_id"]][h["anotador"]] = h["correta"]
    anotadores = sorted({h["anotador"] for h in humanas})

    # κ avaliador × humano (por anotador e pela maioria)
    resultado = {"disponivel": True, "anotadores": anotadores, "n_itens": len(por_registro), "por_anotador": {}}
    for anot in anotadores:
        pares = [(juiz[r], v[anot]) for r, v in por_registro.items() if r in juiz and anot in v]
        if pares:
            j, h = zip(*pares)
            resultado["por_anotador"][anot] = {"n": len(pares), "kappa": est.kappa(j, h),
                                               "concordancia": sum(a == b for a, b in pares) / len(pares)}
    # κ entre humanos (dois primeiros anotadores)
    if len(anotadores) >= 2:
        a1, a2 = anotadores[:2]
        pares = [(v[a1], v[a2]) for v in por_registro.values() if a1 in v and a2 in v]
        if pares:
            x, y = zip(*pares)
            resultado["entre_humanos"] = {"anotadores": [a1, a2], "n": len(pares), "kappa": est.kappa(x, y)}
    # confusão avaliador × maioria humana
    confusao = {"vp": 0, "fp": 0, "fn": 0, "vn": 0}
    for r, v in por_registro.items():
        if r not in juiz:
            continue
        maioria = sum(v.values()) * 2 >= len(v)
        chave = ("v" if juiz[r] == maioria else "f") + ("p" if juiz[r] else "n")
        confusao[chave] += 1
    resultado["confusao_vs_maioria"] = confusao
    ks = [v["kappa"] for v in resultado["por_anotador"].values() if v["kappa"] is not None]
    resultado["kappa_medio"] = sum(ks) / len(ks) if ks else None
    resultado["interpretacao"] = est.interpretar_kappa(resultado["kappa_medio"])
    return resultado


def estatisticas_dados(perguntas: list[dict]) -> dict:
    df = pd.DataFrame(perguntas)
    if df.empty:
        return {}
    info = {"n_perguntas": len(df), "n_bases": df.get("base_id", df["id"]).nunique()}
    for col in ("estrato", "particao", "origem", "tem_resposta"):
        if col in df:
            info[f"por_{col}"] = {str(k): int(v) for k, v in df[col].value_counts(dropna=False).items()}
    kappa_arquivo = config.DIR_EVAL / "kappa_perguntas.json"
    if kappa_arquivo.exists():
        info["kappa_perguntas"] = json.loads(kappa_arquivo.read_text(encoding="utf-8"))
    return info


def estatisticas_corpus() -> dict:
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    caminho = config.snapshot()
    snap = json.loads(caminho.read_text(encoding="utf-8"))
    trechos = gerar_trechos(snap["servicos"])
    datas = sorted(s.get("_ultima_modificacao") for s in snap["servicos"] if s.get("_ultima_modificacao"))
    return {"snapshot": caminho.name, "coletado_em": snap.get("coletado_em"), "orgaos": snap.get("orgaos"),
            "n_servicos": len(snap["servicos"]), "n_trechos": len(trechos),
            "caracteres": sum(len(t["texto"]) for t in trechos),
            "atualizacao_min": datas[0] if datas else None, "atualizacao_max": datas[-1] if datas else None}


def comparar_origens(teste: pd.DataFrame, a: str = "equipe", b: str = "llm") -> dict:
    """Descritiva (não é hipótese, fica fora de Holm): por braço, acerto nas perguntas com resposta
    das perguntas da origem `a` menos as da origem `b`. Os grupos são perguntas diferentes, então o
    bootstrap reamostra perguntas-base inteiras e recalcula a diferença entre as médias."""
    def diferenca(x, dono):
        ma, mb = x[dono == 1], x[dono == 0]
        return float(ma.mean() - mb.mean()) if len(ma) and len(mb) else float("nan")

    resultado = {}
    for braco, g in teste[teste["tem_resposta"] & teste["origem"].isin([a, b])].groupby("braco"):
        if g["origem"].nunique() < 2:
            continue
        r = est.bootstrap(g["acerto"].astype(float).to_numpy(), (g["origem"] == a).astype(float).to_numpy(),
                          estatistica=diferenca, grupos=g["base_id"].tolist())
        r.update({"teste": "bootstrap por pergunta-base (grupos independentes)", "medida": f"acerto {a} - {b}",
                  f"n_{a}": int((g["origem"] == a).sum()), f"n_{b}": int((g["origem"] == b).sum())})
        resultado[braco] = r
    return resultado


def analisar(pasta: Path, caminho_perguntas: Path, pastas_validacao: list[Path] | None = None) -> dict:
    perguntas = metricas.ler_jsonl(caminho_perguntas)
    respostas = metricas.ler_jsonl(pasta / "respostas.jsonl")
    avaliacoes = metricas.ler_jsonl(pasta / "avaliacoes.jsonl")
    df = metricas.tabela(respostas, avaliacoes, perguntas)
    if df.empty:
        raise SystemExit("Nenhuma resposta casada com as perguntas; confira --perguntas e a execução.")
    tem_particao = df["particao"].notna().any()
    validacao = df[df["particao"] == "validacao"] if tem_particao else df.iloc[0:0]
    for extra in pastas_validacao or []:
        d = metricas.tabela(metricas.ler_jsonl(extra / "respostas.jsonl"),
                            metricas.ler_jsonl(extra / "avaliacoes.jsonl"), perguntas)
        if not d.empty:
            validacao = pd.concat([validacao, d[d["particao"] == "validacao"]], ignore_index=True)
    teste = df[df["particao"] == "teste"] if tem_particao else df
    bracos = sorted(df["braco"].unique())

    braco_c1 = escolher_c1(validacao, bracos)
    val_c3 = validacao[validacao["braco"] == "C3"]
    limiar = metricas.calibrar(val_c3, hipoteses.MARGEM_COBERTURA) if not val_c3.empty else \
        {"recuperacao": 0.0, "verificacao": 0.0, "motivo": "sem validação: limiar 0"}
    teste = metricas.aplicar_limiar(teste, limiar["recuperacao"], limiar["verificacao"])

    curvas = {b: metricas.curva_risco_cobertura(teste[teste["braco"] == b])
              for b in bracos if not b.startswith("C1")}
    seguranca = pasta / "seguranca.json"
    resultado = {
        "execucao": pasta.name, "gerado_em": dt.datetime.now().isoformat(timespec="seconds"),
        "manifesto": json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
        if (pasta / "manifesto.json").exists() else {},
        "corpus": estatisticas_corpus(), "dados": estatisticas_dados(perguntas),
        "n_respostas": len(df), "n_avaliadas": int(df["avaliada"].sum()),
        "escolhas_validacao": {"braco_c1": braco_c1, "limiar": limiar, "tem_validacao": not validacao.empty,
                               "pastas_validacao": [p.name for p in pastas_validacao or []]},
        "metricas_por_braco": metricas.resumo(teste, ["braco"]).to_dict("records"),
        "metricas_por_estrato": metricas.resumo(teste, ["braco", "estrato"]).to_dict("records"),
        "metricas_por_origem": metricas.resumo(teste, ["braco", "origem"]).to_dict("records"),
        "origem_equipe_vs_llm": comparar_origens(teste),
        "curvas_risco_cobertura": curvas,
        "hipoteses": hipoteses.testar(teste, braco_c1),
        "avaliador": validar_avaliador(avaliacoes),
        "seguranca": json.loads(seguranca.read_text(encoding="utf-8")) if seguranca.exists() else None,
        "custo_total_usd": float(df["custo_usd"].sum()) if df["custo_usd"].notna().all() else None,
        "modelos": sorted({c["modelo"] for r in respostas for c in r.get("chamadas", [])}),
        "avaliadores": sorted({a["avaliador"] for a in avaliacoes}),
        "periodo": [min(r["data"] for r in respostas), max(r["data"] for r in respostas)],
    }
    return hipoteses.limpar(resultado)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execucao", required=True)
    parser.add_argument("--perguntas", type=Path, default=config.PERGUNTAS)
    parser.add_argument("--validacao", nargs="*", default=[],
                        help="outras pastas de resultados com registros da partição de validação")
    args = parser.parse_args()
    pasta = config.DIR_RESULTADOS / args.execucao
    resultado = analisar(pasta, args.perguntas, [config.DIR_RESULTADOS / v for v in args.validacao])
    (pasta / "analise.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Análise gravada em {pasta / 'analise.json'}")
    for h in ("H1", "H2", "H3", "H4"):
        r = resultado["hipoteses"][h]
        print(f"  {h}: {r['decisao']}  (efeito {r.get('efeito')}, p ajustado {r.get('p_ajustado')})")


if __name__ == "__main__":
    main()
