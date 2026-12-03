"""Testes das hipóteses H1 a H4 (seções 3.3 e 5.4 da proposta), na partição de teste.

| H  | Comparação                          | Medida primária                              | Teste                          |
|----|-------------------------------------|----------------------------------------------|--------------------------------|
| H1 | C2 × C1                             | acerto nas perguntas com resposta            | McNemar exato                  |
| H2 | C3 × C2                             | taxa de respostas incorretas (todas)         | McNemar exato                  |
| H3 | C4 × C4-base                        | Flesch das respostas dadas pelos dois        | Wilcoxon                       |
| H4 | estratos × reescrita, em C2 e C3    | diferença-de-diferenças da lacuna de acerto  | bootstrap por pergunta-base    |

Os quatro p primários passam pela correção de Holm-Bonferroni. Condições
secundárias de cada hipótese (cobertura em H2, não inferioridade da correção
em H3, existência da queda em H4) entram na decisão, com IC de 95%.
C4 × C3 é só descritiva.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from cidadaogpt import config
from cidadaogpt.avaliacao import estatistica as est

MARGEM_COBERTURA = 0.10  # H2: "sem redução relevante da cobertura" = queda menor que 10 p.p.


def _pareado(df: pd.DataFrame, a: str, b: str, coluna: str, filtro=None) -> pd.DataFrame:
    d = df if filtro is None else df[filtro(df)]
    pa = d[d["braco"] == a].set_index("pergunta_id")
    pb = d[d["braco"] == b].set_index("pergunta_id")
    comum = pa.index.intersection(pb.index)
    return pd.DataFrame({"a": pa.loc[comum, coluna], "b": pb.loc[comum, coluna],
                         "base_id": pa.loc[comum, "base_id"]})


def _proporcao(df, a, b, coluna, filtro=None) -> dict:
    par = _pareado(df, a, b, coluna, filtro)
    if par.empty:
        return {"n": 0, "disponivel": False}
    teste = est.mcnemar(par["a"].astype(bool).tolist(), par["b"].astype(bool).tolist())
    ic = est.bootstrap(par["a"].astype(float), par["b"].astype(float), grupos=par["base_id"].tolist())
    return {**teste, "ic_inf": ic["ic_inf"], "ic_sup": ic["ic_sup"], "disponivel": True}


def h1(df, braco_c1: str) -> dict:
    r = _proporcao(df, braco_c1, "C2", "acerto", lambda d: d["tem_resposta"])
    fid = _pareado(df, braco_c1, "C2", "fidelidade", lambda d: d["fidelidade"].notna()).dropna()
    r["fidelidade"] = est.bootstrap(fid["a"], fid["b"], grupos=fid["base_id"].tolist()) if len(fid) else None
    r.update(comparacao=f"C2 × {braco_c1}", medida="acerto (perguntas com resposta)")
    r["apoia"] = bool(r.get("disponivel") and r["efeito"] > 0)
    return r


def h2(df) -> dict:
    r = _proporcao(df, "C2", "C3", "incorreta")
    cob = _pareado(df, "C2", "C3", "respondeu", lambda d: d["tem_resposta"])
    r["cobertura"] = est.bootstrap(cob["a"].astype(float), cob["b"].astype(float),
                                   grupos=cob["base_id"].tolist()) if len(cob) else None
    r.update(comparacao="C3 × C2", medida="respostas incorretas (todas as perguntas)",
             margem_cobertura=MARGEM_COBERTURA)
    cobertura_ok = r["cobertura"] is not None and r["cobertura"]["ic_inf"] > -MARGEM_COBERTURA
    r["cobertura_ok"] = bool(cobertura_ok)
    r["apoia"] = bool(r.get("disponivel") and r["efeito"] < 0 and cobertura_ok)
    return r


def h3(df) -> dict:
    par = _pareado(df, "C4-base", "C4", "flesch", lambda d: d["flesch"].notna()).dropna()
    if par.empty:
        return {"disponivel": False, "comparacao": "C4 × C4-base", "medida": "Flesch"}
    w = est.wilcoxon(par["a"], par["b"])
    ic = est.bootstrap(par["a"], par["b"], grupos=par["base_id"].tolist())
    corr = _proporcao(df, "C4-base", "C4", "acerto", lambda d: d["tem_resposta"])
    nao_inferior = corr.get("disponivel") and corr["ic_inf"] > -config.MARGEM_NAO_INFERIORIDADE
    return {**w, "efeito": ic["estimativa"], "ic_inf": ic["ic_inf"], "ic_sup": ic["ic_sup"],
            "flesch_a": float(par["a"].mean()), "flesch_b": float(par["b"].mean()),
            "correcao": corr, "margem_nao_inferioridade": config.MARGEM_NAO_INFERIORIDADE,
            "nao_inferior": bool(nao_inferior), "comparacao": "C4 × C4-base",
            "medida": "Flesch (respostas dadas pelas duas)", "disponivel": True,
            "apoia": bool(ic["estimativa"] > 0 and nao_inferior)}


def _lacunas(df: pd.DataFrame, braco: str) -> pd.Series:
    """Por pergunta-base: acerto no formal − média do acerto em informal e com ruído."""
    d = df[(df["braco"] == braco) & df["tem_resposta"]]
    tab = d.pivot_table(index="base_id", columns="estrato", values="acerto", aggfunc="mean")
    if not {"formal", "informal", "ruido"} <= set(tab.columns):
        return pd.Series(dtype=float)
    tab = tab.dropna(subset=["formal", "informal", "ruido"])
    return tab["formal"] - (tab["informal"] + tab["ruido"]) / 2


def h4(df) -> dict:
    resultado = {"comparacao": "estratos × reescrita (C2 e C3)",
                 "medida": "lacuna de acerto formal − (informal, ruído)"}
    por_condicao, deltas = {}, []
    for cond in ("C2", "C3"):
        sem, com = _lacunas(df, f"{cond} sem reescrita"), _lacunas(df, cond)
        comum = sem.index.intersection(com.index)
        if len(comum) == 0:
            continue
        queda = est.bootstrap(sem.loc[comum].to_numpy(), grupos=list(comum))
        did = est.bootstrap(com.loc[comum].to_numpy(), sem.loc[comum].to_numpy(), grupos=list(comum))
        por_condicao[cond] = {"lacuna_sem_reescrita": queda, "reducao_pela_reescrita": did, "n_bases": len(comum)}
        deltas.append(pd.DataFrame({"sem": sem.loc[comum], "com": com.loc[comum]}))
    if not deltas:
        return {**resultado, "disponivel": False}
    juntos = pd.concat(deltas, keys=list(por_condicao), names=["cond", "base_id"]).reset_index()
    did = est.bootstrap(juntos["com"].to_numpy(), juntos["sem"].to_numpy(), grupos=juntos["base_id"].tolist())
    queda = est.bootstrap(juntos["sem"].to_numpy(), grupos=juntos["base_id"].tolist())
    return {**resultado, "disponivel": True, "por_condicao": por_condicao,
            "efeito": did["estimativa"], "ic_inf": did["ic_inf"], "ic_sup": did["ic_sup"], "p": did["p"],
            "teste": "bootstrap pareado por pergunta-base", "queda": queda,
            "queda_existe": bool(queda["ic_inf"] > 0),
            "apoia": bool(queda["ic_inf"] > 0 and did["estimativa"] > 0)}


def descritiva_c4_c3(df) -> dict:
    r = _proporcao(df, "C3", "C4", "acerto", lambda d: d["tem_resposta"])
    fl = _pareado(df, "C3", "C4", "flesch", lambda d: d["flesch"].notna()).dropna()
    r["flesch"] = est.bootstrap(fl["a"], fl["b"], grupos=fl["base_id"].tolist()) if len(fl) else None
    r.update(comparacao="C4 × C3 (descritiva)", medida="acerto e Flesch")
    return r


def testar(df_teste: pd.DataFrame, braco_c1: str) -> dict:
    resultados = {"H1": h1(df_teste, braco_c1), "H2": h2(df_teste), "H3": h3(df_teste), "H4": h4(df_teste)}
    pvals = {h: r["p"] for h, r in resultados.items() if r.get("disponivel") and r.get("p") is not None}
    ajustados = est.holm(pvals) if pvals else {}
    for h, r in resultados.items():
        r["p_ajustado"] = ajustados.get(h)
        r["significativo"] = bool(r["p_ajustado"] is not None and r["p_ajustado"] < config.ALFA)
        r["decisao"] = ("sem dados" if not r.get("disponivel") else
                        "apoiada" if r["significativo"] and r["apoia"] else "não apoiada")
    resultados["C4xC3"] = descritiva_c4_c3(df_teste)
    return resultados


def limpar(obj):
    """Converte tipos numpy (e NaN) para valores serializáveis em JSON."""
    if isinstance(obj, dict):
        return {k: limpar(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [limpar(v) for v in obj]
    if isinstance(obj, (np.floating,)):
        return None if np.isnan(obj) else float(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, float) and np.isnan(obj):
        return None
    return obj
