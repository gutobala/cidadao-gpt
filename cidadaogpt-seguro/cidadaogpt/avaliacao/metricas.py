"""Métricas por braço do experimento (condição × reescrita) e por estrato.

Definições, por pergunta:
- com resposta na base: acerto = respondeu e a resposta é correta;
- sem resposta na base: acerto = se absteve (recusa correta);
- incorreta = respondeu e (a pergunta não tem resposta ou a resposta está errada);
- cobertura = fração das perguntas com resposta em que o sistema respondeu;
- acurácia seletiva = acertos entre as respondidas; risco = 1 − acurácia seletiva.

Abstenção por limiar: C3, C4-base e C4 rodam no experimento SEM limiar (limiar 0),
guardando as confianças. O limiar é calibrado na partição de validação pela curva
risco-cobertura (Geifman; El-Yaniv, 2017) e aplicado aqui, na análise. Assim a mesma
execução serve para traçar a curva inteira e para o teste das hipóteses.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from cidadaogpt.avaliacao.legibilidade import flesch
from cidadaogpt.config import custo_chamadas


def ler_jsonl(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    return [json.loads(l) for l in caminho.read_text(encoding="utf-8").splitlines() if l.strip()]


def braco(registro: dict) -> str:
    if registro["condicao"] == "C1":
        return f"C1 ({registro.get('variante_c1') or 'zero-shot'})"
    return registro["condicao"] + ("" if registro.get("reescrita") else " sem reescrita")


def _rank_servico(recuperados: list[dict], gabarito: list[str]) -> int | None:
    ordem = list(dict.fromkeys(r["servico_id"] for r in recuperados))
    for i, sid in enumerate(ordem, 1):
        if sid in gabarito:
            return i
    return None


def pelo_gabarito_atual(avaliacao: dict, pergunta: dict) -> dict:
    """Correção e cobertura de fatos refeitas com o gabarito atual da pergunta, sem novo julgamento.

    O avaliador julga cada fato do gabarito vigente na hora. Se o gabarito mudou depois (os cortes e
    correções de texto de 07/12/2026), os fatos que saíram deixam de contar. Incorreta se um fato atual
    julgado está ausente ou contradito, ou se há erro extra; correta se todos os fatos atuais foram
    julgados presentes; senão (um fato atual mudou de texto e não foi julgado), fica o valor gravado."""
    if avaliacao.get("correta") is None or not avaliacao.get("fatos"):
        return avaliacao
    status = {f["fato"]: f["status"] for f in avaliacao["fatos"]}
    atuais = pergunta.get("fatos") or []
    julgados = [status[f] for f in atuais if f in status]
    if not julgados:
        return avaliacao
    if any(s != "presente" for s in julgados) or avaliacao.get("erros_extras"):
        correta = False
    elif len(julgados) == len(atuais):
        correta = True
    else:
        correta = avaliacao["correta"]
    return {**avaliacao, "correta": correta,
            "cobertura_fatos": sum(s == "presente" for s in julgados) / len(julgados)}


def tabela(respostas: list[dict], avaliacoes: list[dict], perguntas: list[dict]) -> pd.DataFrame:
    """Uma linha por resposta, com o gabarito e a avaliação."""
    por_pergunta = {p["id"]: p for p in perguntas}
    por_registro = {a["registro_id"]: a for a in avaliacoes}
    linhas = []
    for r in respostas:
        p = por_pergunta.get(r.get("pergunta_id"))
        if p is None:
            continue
        a = pelo_gabarito_atual(por_registro.get(r["id"], {}), p)
        tem = p.get("tem_resposta", True)
        linhas.append({
            "registro_id": r["id"], "pergunta_id": p["id"], "base_id": p.get("base_id", p["id"]),
            "estrato": p.get("estrato"), "particao": p.get("particao"), "tem_resposta": tem,
            "origem": (p.get("origem") or "").split("+")[0] or None,  # "equipe+regras" -> "equipe"
            "condicao": r["condicao"], "reescrita": r.get("reescrita"), "variante_c1": r.get("variante_c1"),
            "braco": braco(r), "erro": r.get("erro"),
            "respondeu_modelo": bool(r.get("respondeu")) and not r.get("erro"),
            "conf_recuperacao": r.get("conf_recuperacao"), "conf_verificacao": r.get("conf_verificacao"),
            "rank_servico": _rank_servico(r.get("recuperados", []), p.get("servicos", [])) if tem else None,
            "correta": a.get("correta"), "cobertura_fatos": a.get("cobertura_fatos"),
            "fidelidade": a.get("fidelidade"), "avaliada": bool(a),
            "flesch": flesch(r.get("resposta", "")) if r.get("respondeu") else None,
            "latencia_s": r.get("latencia_s"),
            "custo_usd": custo_chamadas(r.get("chamadas", [])),
            "tokens": sum(c["tokens_entrada"] + c["tokens_saida"] for c in r.get("chamadas", [])),
        })
    return pd.DataFrame(linhas)


def aplicar_limiar(df: pd.DataFrame, limiar_recuperacao: float = 0.0, limiar_verificacao: float = 0.0) -> pd.DataFrame:
    """Decisão final de responder e os indicadores de acerto, com os limiares dados
    (só afetam as linhas que têm confiança de verificação, isto é, C3 e C4)."""
    df = df.copy()
    tem_cove = df["conf_verificacao"].notna() | df["condicao"].isin(["C3", "C4-base", "C4"])
    conf_v = df["conf_verificacao"].fillna(0.0)
    conf_r = df["conf_recuperacao"].fillna(0.0)
    passa = (conf_v >= limiar_verificacao) & (conf_r >= limiar_recuperacao)
    df["respondeu"] = df["respondeu_modelo"] & (~tem_cove | passa)
    correta = df["correta"].eq(True)
    df["acerto"] = np.where(df["tem_resposta"], df["respondeu"] & correta, ~df["respondeu"])
    df["incorreta"] = df["respondeu"] & (~df["tem_resposta"] | ~correta)
    return df


def confianca(df: pd.DataFrame) -> pd.Series:
    """Escore para a curva risco-cobertura: confiança da verificação (C3/C4) ou da recuperação (C2)."""
    return df["conf_verificacao"].fillna(df["conf_recuperacao"]).fillna(0.0)


def curva_risco_cobertura(df: pd.DataFrame) -> dict:
    """Curva sobre as respostas de um braço, ordenadas pela confiança (maior primeiro).
    Cobertura = fração de todas as perguntas respondidas; risco = fração incorreta entre as respondidas."""
    base = df[df["respondeu_modelo"]].copy()
    n_total = len(df)
    if base.empty or n_total == 0:
        return {"cobertura": [], "risco": [], "limiares": [], "aurc": None}
    base["conf"] = confianca(base)
    correta = base["correta"].eq(True)
    base["erro_resp"] = ~base["tem_resposta"] | ~correta
    base = base.sort_values("conf", ascending=False)
    erros = base["erro_resp"].to_numpy().cumsum()
    n = np.arange(1, len(base) + 1)
    cobertura = n / n_total
    risco = erros / n
    aurc = float(np.trapezoid(risco, cobertura)) if len(base) > 1 else float(risco[0] * cobertura[0])
    return {"cobertura": cobertura.round(4).tolist(), "risco": risco.round(4).tolist(),
            "limiares": base["conf"].round(4).tolist(), "aurc": aurc}


def calibrar(df_validacao: pd.DataFrame, margem_cobertura: float) -> dict:
    """Limiar que minimiza o risco sem derrubar a cobertura mais que `margem_cobertura`
    em relação à cobertura sem limiar. Use só a partição de validação."""
    com_resposta = df_validacao[df_validacao["tem_resposta"]]
    if com_resposta.empty:
        return {"recuperacao": 0.0, "verificacao": 0.0, "motivo": "validação vazia"}
    cobertura_base = aplicar_limiar(com_resposta)["respondeu"].mean()
    valores_v = sorted(set(df_validacao["conf_verificacao"].dropna().round(4)) | {0.0})
    valores_r = sorted(set(np.quantile(df_validacao["conf_recuperacao"].dropna(), [0, .1, .2, .3]).round(4))
                       if df_validacao["conf_recuperacao"].notna().any() else {0.0})
    melhor = {"recuperacao": 0.0, "verificacao": 0.0, "risco": None}
    for tr in valores_r:
        for tv in valores_v:
            d = aplicar_limiar(df_validacao, tr, tv)
            resp = d[d["respondeu"]]
            cobertura = d[d["tem_resposta"]]["respondeu"].mean()
            if cobertura < cobertura_base - margem_cobertura or resp.empty:
                continue
            risco = resp["incorreta"].mean()
            if melhor["risco"] is None or risco < melhor["risco"] - 1e-12:
                melhor = {"recuperacao": float(tr), "verificacao": float(tv), "risco": float(risco),
                          "cobertura": float(cobertura)}
    melhor["cobertura_sem_limiar"] = float(cobertura_base)
    return melhor


def resumo(df: pd.DataFrame, por: list[str]) -> pd.DataFrame:
    """Métricas agregadas. Espera o df já com `aplicar_limiar`."""
    def agregar(g: pd.DataFrame) -> pd.Series:
        com = g[g["tem_resposta"]]
        sem = g[~g["tem_resposta"]]
        resp = g[g["respondeu"]]
        ranks = com["rank_servico"]
        busca = com["condicao"].ne("C1").any()
        return pd.Series({
            "n": len(g),
            "acerto": g["acerto"].mean(),
            "correcao": com["acerto"].mean() if len(com) else np.nan,
            "incorretas": g["incorreta"].mean(),
            "cobertura": com["respondeu"].mean() if len(com) else np.nan,
            "acuracia_seletiva": (1 - resp["incorreta"].mean()) if len(resp) else np.nan,
            "recusa_correta": (~sem["respondeu"]).mean() if len(sem) else np.nan,
            "fidelidade": g["fidelidade"].mean(),
            "cobertura_fatos": g["cobertura_fatos"].mean(),
            "recall@1": (ranks == 1).mean() if busca and len(com) else np.nan,
            "recall@5": (ranks <= 5).mean() if busca and len(com) else np.nan,
            "mrr": ranks.map(lambda r: 1 / r if pd.notna(r) else 0).mean() if busca and len(com) else np.nan,
            "flesch": g["flesch"].mean(),
            "latencia_s": g["latencia_s"].mean(),
            "custo_usd": g["custo_usd"].mean() if g["custo_usd"].notna().all() else np.nan,
            "erros_execucao": g["erro"].notna().sum(),
        })
    return df.groupby(por, dropna=False).apply(agregar, include_groups=False).reset_index()
