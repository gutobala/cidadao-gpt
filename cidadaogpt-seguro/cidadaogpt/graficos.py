"""Gráficos (plotly) usados pela tela e pelo relatório: uma só fonte para os dois."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

# Paleta categórica fixa: cada braço tem sempre a mesma cor.
CORES = {
    "C1": "#8c8c8c", "C2": "#2f6fb3", "C2 sem reescrita": "#8fb4dd", "C3": "#1b7f5a",
    "C3 sem reescrita": "#86c7a9", "C4-base": "#c9822b", "C4": "#a23b72",
}
ORDEM_BRACOS = ["C1", "C2 sem reescrita", "C2", "C3 sem reescrita", "C3", "C4-base", "C4"]
ESTRATOS = {"formal": "Formal", "informal": "Informal", "ruido": "Com ruído"}


def cor(braco: str) -> str:
    return CORES.get(braco, CORES["C1"] if braco.startswith("C1") else "#555555")


def ordenar(bracos) -> list[str]:
    def chave(b):
        base = "C1" if b.startswith("C1") else b
        return ORDEM_BRACOS.index(base) if base in ORDEM_BRACOS else 99
    return sorted(bracos, key=chave)


def _layout(fig: go.Figure, titulo: str, eixo_y: str, altura: int = 380) -> go.Figure:
    fig.update_layout(title=titulo, yaxis_title=eixo_y, height=altura, template="plotly_white",
                      margin=dict(l=50, r=20, t=50, b=40), legend=dict(orientation="h", y=-0.18),
                      font=dict(family="Segoe UI, Arial, sans-serif", size=13))
    return fig


def barras_busca(linhas: list[dict], k: int = 5) -> go.Figure:
    nomes = [l["buscador"] for l in linhas]
    fig = go.Figure()
    for metrica, rotulo, c in [("recall@1", "Recall@1", "#2f6fb3"), (f"recall@{k}", f"Recall@{k}", "#86c7a9"),
                               ("mrr", "MRR", "#c9822b")]:
        fig.add_bar(name=rotulo, x=nomes, y=[l["metricas"]["total"][metrica] for l in linhas], marker_color=c,
                    hovertemplate="%{x}<br>" + rotulo + ": %{y:.2f}<extra></extra>")
    fig.update_yaxes(range=[0, 1.05])
    return _layout(fig, "Recuperação do serviço correto", "proporção", 420)


def barras_por_estrato(por_estrato: pd.DataFrame, metrica: str, rotulo: str) -> go.Figure:
    fig = go.Figure()
    for estrato, nome in ESTRATOS.items():
        d = por_estrato[por_estrato["estrato"] == estrato].set_index("braco")
        bracos = ordenar(d.index)
        fig.add_bar(name=nome, x=bracos, y=[d.loc[b, metrica] for b in bracos],
                    hovertemplate="%{x}<br>" + nome + ": %{y:.2f}<extra></extra>")
    fig.update_yaxes(range=[0, 1.05])
    return _layout(fig, f"{rotulo} por estrato linguístico", rotulo)


def barras_metrica(por_braco: pd.DataFrame, metrica: str, rotulo: str, intervalo=(0, 1.05)) -> go.Figure:
    d = por_braco.set_index("braco")
    bracos = [b for b in ordenar(d.index) if pd.notna(d.loc[b, metrica])]
    fig = go.Figure(go.Bar(x=bracos, y=[d.loc[b, metrica] for b in bracos], marker_color=[cor(b) for b in bracos],
                           hovertemplate="%{x}: %{y:.2f}<extra></extra>"))
    if intervalo:
        fig.update_yaxes(range=list(intervalo))
    return _layout(fig, rotulo, rotulo)


def curvas_risco_cobertura(curvas: dict, limiar: dict | None = None) -> go.Figure:
    fig = go.Figure()
    for b in ordenar(curvas):
        c = curvas[b]
        if not c.get("cobertura"):
            continue
        aurc = f" (AURC {c['aurc']:.3f})" if c.get("aurc") is not None else ""
        fig.add_scatter(x=c["cobertura"], y=c["risco"], mode="lines", name=b + aurc, line=dict(color=cor(b), width=2),
                        customdata=c["limiares"],
                        hovertemplate="cobertura %{x:.2f}<br>risco %{y:.2f}<br>confiança ≥ %{customdata:.2f}<extra>"
                                      + b + "</extra>")
    fig.update_xaxes(title="cobertura (fração de perguntas respondidas)", range=[0, 1])
    fig.update_yaxes(range=[0, 1])
    titulo = "Curva risco-cobertura"
    if limiar and limiar.get("verificacao"):
        titulo += f" — limiar escolhido na validação: {limiar['verificacao']:.2f}"
    return _layout(fig, titulo, "risco (fração de respostas incorretas)", 420)


def efeitos_hipoteses(hipoteses: dict) -> go.Figure:
    """Efeito e IC de 95% de cada hipótese (escalas diferentes: um painel por hipótese seria
    mais fiel; aqui as proporções ficam juntas e o Flesch vai em nota)."""
    nomes, efeitos, inf, sup, cores = [], [], [], [], []
    for h in ("H1", "H2", "H4"):
        r = hipoteses.get(h, {})
        if not r.get("disponivel"):
            continue
        nomes.append(f"{h}: {r['comparacao']}")
        efeitos.append(r["efeito"])
        inf.append(r["efeito"] - r["ic_inf"])
        sup.append(r["ic_sup"] - r["efeito"])
        cores.append("#1b7f5a" if r["decisao"] == "apoiada" else "#8c8c8c")
    fig = go.Figure(go.Scatter(x=efeitos, y=nomes, mode="markers", marker=dict(size=11, color=cores),
                               error_x=dict(type="data", symmetric=False, array=sup, arrayminus=inf, thickness=2),
                               hovertemplate="%{y}<br>efeito %{x:.3f}<extra></extra>"))
    fig.add_vline(x=0, line_dash="dot", line_color="#555")
    fig.update_xaxes(title="efeito (diferença de proporções) e IC 95%")
    return _layout(fig, "Efeitos estimados (verde = hipótese apoiada)", "", 300)
