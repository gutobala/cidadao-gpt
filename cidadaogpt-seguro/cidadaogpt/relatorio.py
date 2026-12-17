"""Relatório completo de uma execução: HTML autocontido (com gráficos) e Markdown (tabelas para o artigo).

Lê `resultados/<execucao>/analise.json` (gerado por `analisar.py`) e o
comparativo de busca mais recente de `resultados/busca/`.

Uso:
    python -m cidadaogpt.relatorio --execucao principal [--busca resultados/busca/prototipo.json]
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
from pathlib import Path

import pandas as pd

from cidadaogpt import config, graficos
from cidadaogpt.avaliacao.estatistica import interpretar_kappa

NOMES_METRICAS = {
    "n": "n", "correcao": "Correção", "incorretas": "Incorretas", "cobertura": "Cobertura",
    "acuracia_seletiva": "Acurácia seletiva", "recusa_correta": "Recusa correta", "fidelidade": "Fidelidade",
    "recall@1": "Recall@1", "recall@5": "Recall@5", "mrr": "MRR", "flesch": "Flesch",
    "latencia_s": "Latência (s)", "custo_usd": "Custo (US$)",
}


def num(x, casas: int = 2, pct: bool = False) -> str:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "—"
    if pct:
        return f"{100 * x:.1f}%".replace(".", ",")
    if isinstance(x, int) or (isinstance(x, float) and x.is_integer() and casas == 0):
        return f"{int(x):,}".replace(",", ".")
    return f"{x:.{casas}f}".replace(".", ",")


def p_valor(p) -> str:
    if p is None:
        return "—"
    return "< 0,001" if p < 0.001 else num(p, 3)


def tabela_md(cab: list[str], linhas: list[list[str]]) -> str:
    out = ["| " + " | ".join(cab) + " |", "|" + "---|" * len(cab)]
    out += ["| " + " | ".join(str(c) for c in l) + " |" for l in linhas]
    return "\n".join(out)


def tabela_html(cab: list[str], linhas: list[list[str]]) -> str:
    th = "".join(f"<th>{html.escape(c)}</th>" for c in cab)
    trs = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in l) + "</tr>" for l in linhas)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>"


class Documento:
    """Acumula o mesmo conteúdo em HTML e em Markdown."""

    def __init__(self):
        self.html: list[str] = []
        self.md: list[str] = []

    def titulo(self, texto: str, nivel: int = 2):
        self.html.append(f"<h{nivel}>{html.escape(texto)}</h{nivel}>")
        self.md.append("#" * nivel + " " + texto + "\n")

    def paragrafo(self, texto: str):
        self.html.append(f"<p>{html.escape(texto)}</p>")
        self.md.append(texto + "\n")

    def lista(self, itens: list[str]):
        self.html.append("<ul>" + "".join(f"<li>{html.escape(i)}</li>" for i in itens) + "</ul>")
        self.md.append("\n".join(f"- {i}" for i in itens) + "\n")

    def tabela(self, cab, linhas, legenda: str | None = None):
        if legenda:
            self.html.append(f"<p class='legenda'>{html.escape(legenda)}</p>")
            self.md.append(f"*{legenda}*\n")
        self.html.append(tabela_html(cab, linhas))
        self.md.append(tabela_md(cab, linhas) + "\n")

    def grafico(self, fig):
        self.html.append(f"<div class='grafico'>{fig.to_html(full_html=False, include_plotlyjs=False)}</div>")

    def bruto(self, trecho_html: str):
        self.html.append(trecho_html)


def secao_resumo(doc: Documento, a: dict):
    h = a["hipoteses"]
    cards = []
    for nome in ("H1", "H2", "H3", "H4"):
        r = h[nome]
        classe = {"apoiada": "ok", "não apoiada": "nao"}.get(r["decisao"], "sem")
        efeito = num(r.get("efeito"), 1 if nome == "H3" else 3)
        ic = f"IC 95% [{num(r.get('ic_inf'), 3)}; {num(r.get('ic_sup'), 3)}]" if r.get("disponivel") else ""
        cards.append(f"<div class='card {classe}'><div class='h'>{nome}</div>"
                     f"<div class='dec'>{html.escape(r['decisao'])}</div>"
                     f"<div class='cmp'>{html.escape(r.get('comparacao', ''))}</div>"
                     f"<div class='num'>efeito {efeito} · {ic} · p aj. {p_valor(r.get('p_ajustado'))}</div></div>")
    doc.titulo("Resumo")
    doc.bruto("<div class='cards'>" + "".join(cards) + "</div>")
    doc.md.append(tabela_md(["Hipótese", "Comparação", "Efeito", "IC 95%", "p", "p ajustado (Holm)", "Decisão"],
                            [[n, h[n].get("comparacao", ""), num(h[n].get("efeito"), 3),
                              f"[{num(h[n].get('ic_inf'), 3)}; {num(h[n].get('ic_sup'), 3)}]",
                              p_valor(h[n].get("p")), p_valor(h[n].get("p_ajustado")), h[n]["decisao"]]
                             for n in ("H1", "H2", "H3", "H4")]) + "\n")
    esc = a["escolhas_validacao"]
    doc.paragrafo(f"Escolhas feitas na partição de validação, antes do teste: variante da C1 = {esc['braco_c1']}; "
                  f"limiar de verificação = {num(esc['limiar'].get('verificacao'))}, limiar de recuperação = "
                  f"{num(esc['limiar'].get('recuperacao'))}. Nível de significância {num(config.ALFA)}, "
                  f"com correção de Holm-Bonferroni sobre as quatro hipóteses.")


def secao_corpus_dados(doc: Documento, a: dict):
    c = a["corpus"]
    doc.titulo("Corpus e conjunto de referência")
    doc.paragrafo(f"Snapshot {c['snapshot']} (coletado em {c.get('coletado_em')}): {num(c['n_servicos'], 0)} serviços, "
                  f"{num(c['n_trechos'], 0)} trechos, {num(c['caracteres'], 0)} caracteres; datas de atualização "
                  f"entre {c.get('atualizacao_min')} e {c.get('atualizacao_max')}.")
    if c.get("orgaos"):
        doc.tabela(["Órgão", "SIORG", "Serviços para cidadãos", "Total no órgão"],
                   [[o["sigla"], s, o["cidadaos"], o["total"]] for s, o in c["orgaos"].items()])
    d = a.get("dados", {})
    if d:
        partes = [f"{num(d['n_perguntas'], 0)} perguntas ({num(d['n_bases'], 0)} perguntas-base)"]
        if "por_estrato" in d:
            partes.append("por estrato: " + ", ".join(f"{k} {v}" for k, v in d["por_estrato"].items()))
        if "por_particao" in d:
            partes.append("partições: " + ", ".join(f"{k} {v}" for k, v in d["por_particao"].items()))
        if "por_tem_resposta" in d:
            sem = d["por_tem_resposta"].get("False", 0)
            partes.append(f"{sem} sem resposta na base")
        doc.paragrafo("; ".join(partes) + ".")
        if "kappa_perguntas" in d:
            k = d["kappa_perguntas"]
            doc.paragrafo(f"Concordância entre anotadores na revisão das perguntas: κ = {num(k.get('kappa'))} "
                          f"({interpretar_kappa(k.get('kappa'))}), n = {k.get('n')}.")


def secao_busca(doc: Documento, busca: dict | None):
    doc.titulo("Recuperação: BM25 × embeddings × busca híbrida")
    if not busca:
        doc.paragrafo("Sem comparativo de busca: rode python -m cidadaogpt.comparar_busca.")
        return
    k = busca["k"]
    doc.paragrafo(f"{busca['n_trechos']} trechos no índice ({busca['n_distratores']} de distratores), perguntas de "
                  f"{busca['perguntas']} (partição {busca.get('particao') or 'todas'}).")
    linhas = [[l["buscador"], num(l["metricas"]["total"]["recall@1"]), num(l["metricas"]["total"][f"recall@{k}"]),
               num(l["metricas"]["total"]["mrr"])] for l in busca["linhas"]]
    doc.tabela(["Buscador", "Recall@1", f"Recall@{k}", "MRR"], linhas)
    doc.grafico(graficos.barras_busca(busca["linhas"], k))
    # 2×2: ganho da instrução no Qwen3 descontado o ganho no BGE-M3 (controle)
    densas = {(l["modelo"], l["instrucao"]): l["metricas"]["total"]["mrr"] for l in busca["linhas"] if l["tipo"] == "densa"}
    ganhos = {m: densas[(m, True)] - densas[(m, False)] for m in {m for m, _ in densas}
              if (m, True) in densas and (m, False) in densas}
    if "bge-m3" in ganhos:
        itens = [f"{m}: ganho da instrução no MRR = {num(g, 3)}" for m, g in sorted(ganhos.items())]
        itens += [f"{m} descontado o controle (BGE-M3): {num(g - ganhos['bge-m3'], 3)}"
                  for m, g in sorted(ganhos.items()) if m != "bge-m3"]
        doc.paragrafo("Experimento 2×2 (instrução de tarefa): o BGE-M3 não foi treinado com instruções e serve de controle.")
        doc.lista(itens)


def secao_hipoteses(doc: Documento, a: dict):
    h = a["hipoteses"]
    doc.titulo("Testes das hipóteses")
    doc.grafico(graficos.efeitos_hipoteses(h))
    textos = {
        "H1": "RAG sobre as Cartas de Serviços supera o prompting sem recuperação em correção factual.",
        "H2": "A abstenção calibrada (limiar + verificação) reduz as respostas incorretas sem redução relevante da cobertura.",
        "H3": "O modelo aberto ajustado por QLoRA produz respostas mais legíveis que o mesmo modelo sem ajuste, sem perda de correção.",
        "H4": "O desempenho cai em consultas informais ou com ruído, e a reescrita de consulta reduz essa diferença.",
    }
    for nome in ("H1", "H2", "H3", "H4"):
        r = h[nome]
        doc.titulo(f"{nome} — {r['decisao']}", 3)
        doc.paragrafo(textos[nome])
        if not r.get("disponivel"):
            doc.paragrafo("Sem dados suficientes nesta execução (faltam braços ou avaliações).")
            continue
        itens = [f"Comparação: {r['comparacao']}; medida: {r['medida']}.",
                 f"Teste: {r.get('teste')}; p = {p_valor(r.get('p'))}; p ajustado (Holm) = {p_valor(r.get('p_ajustado'))}.",
                 f"Efeito: {num(r.get('efeito'), 3)} (IC 95% {num(r.get('ic_inf'), 3)} a {num(r.get('ic_sup'), 3)})."]
        if nome in ("H1", "H2"):
            itens.insert(1, f"Taxas: {num(r.get('taxa_a'), pct=True)} → {num(r.get('taxa_b'), pct=True)} "
                            f"(n = {r.get('n')}; discordantes: {r.get('so_a')} só no primeiro, {r.get('so_b')} só no segundo).")
        if nome == "H1" and r.get("fidelidade"):
            f = r["fidelidade"]
            itens.append(f"Fidelidade à fonte oficial: diferença {num(f['estimativa'], 3)} "
                         f"(IC {num(f['ic_inf'], 3)} a {num(f['ic_sup'], 3)}).")
        if nome == "H2" and r.get("cobertura"):
            c = r["cobertura"]
            itens.append(f"Cobertura: diferença {num(c['estimativa'], 3)} (IC {num(c['ic_inf'], 3)} a "
                         f"{num(c['ic_sup'], 3)}); margem tolerada {num(r['margem_cobertura'])} → "
                         f"{'dentro' if r['cobertura_ok'] else 'fora'} da margem.")
        if nome == "H3":
            itens.insert(1, f"Flesch médio: {num(r['flesch_a'], 1)} (C4-base) → {num(r['flesch_b'], 1)} (C4).")
            corr = r["correcao"]
            if corr.get("disponivel"):
                itens.append(f"Não inferioridade da correção: diferença {num(corr['efeito'], 3)}, limite inferior do IC "
                             f"{num(corr['ic_inf'], 3)} contra a margem −{num(r['margem_nao_inferioridade'])} → "
                             f"{'não inferior' if r['nao_inferior'] else 'não demonstrada'}.")
        if nome == "H4":
            q = r["queda"]
            itens.insert(1, f"Lacuna formal − (informal, ruído) sem reescrita: {num(q['estimativa'], 3)} "
                            f"(IC {num(q['ic_inf'], 3)} a {num(q['ic_sup'], 3)}).")
            for cond, v in r.get("por_condicao", {}).items():
                itens.append(f"{cond}: redução da lacuna pela reescrita = {num(v['reducao_pela_reescrita']['estimativa'], 3)} "
                             f"(IC {num(v['reducao_pela_reescrita']['ic_inf'], 3)} a "
                             f"{num(v['reducao_pela_reescrita']['ic_sup'], 3)}; {v['n_bases']} perguntas-base).")
        doc.lista(itens)
    d = h.get("C4xC3", {})
    if d.get("disponivel"):
        doc.titulo("Comparação descritiva: alternativa local (C4) × LLM comercial (C3)", 3)
        doc.paragrafo(f"Acerto: {num(d.get('taxa_a'), pct=True)} (C3) e {num(d.get('taxa_b'), pct=True)} (C4); "
                      f"diferença {num(d.get('efeito'), 3)} (IC {num(d.get('ic_inf'), 3)} a {num(d.get('ic_sup'), 3)}). "
                      "Comparação sem teste de hipótese, mostrada para a questão prática de adoção.")


def secao_metricas(doc: Documento, a: dict):
    por_braco = pd.DataFrame(a["metricas_por_braco"])
    por_estrato = pd.DataFrame(a["metricas_por_estrato"])
    colunas = ["n", "correcao", "incorretas", "cobertura", "acuracia_seletiva", "recusa_correta", "fidelidade",
               "recall@1", "recall@5", "flesch", "latencia_s", "custo_usd"]
    doc.titulo("Métricas por braço (partição de teste)")
    linhas = []
    for b in graficos.ordenar(por_braco["braco"]):
        r = por_braco[por_braco["braco"] == b].iloc[0]
        linhas.append([b] + [num(r[c], 0 if c == "n" else (1 if c == "flesch" else (4 if c == "custo_usd" else 2)))
                             for c in colunas])
    doc.tabela(["Braço"] + [NOMES_METRICAS[c] for c in colunas], linhas)

    doc.titulo("Abstenção: risco × cobertura", 3)
    doc.grafico(graficos.curvas_risco_cobertura(a["curvas_risco_cobertura"], a["escolhas_validacao"]["limiar"]))
    doc.titulo("Acessibilidade (Flesch adaptado)", 3)
    doc.grafico(graficos.barras_metrica(por_braco, "flesch", "Índice de Flesch médio", intervalo=None))
    doc.titulo("Equidade entre estratos linguísticos", 3)
    if not por_estrato.empty:
        doc.grafico(graficos.barras_por_estrato(por_estrato, "correcao", "Correção"))
        linhas = []
        for b in graficos.ordenar(por_estrato["braco"].unique()):
            d = por_estrato[por_estrato["braco"] == b].set_index("estrato")
            linhas.append([b] + [num(d.loc[e, "correcao"]) if e in d.index else "—" for e in graficos.ESTRATOS])
        doc.tabela(["Braço"] + list(graficos.ESTRATOS.values()), linhas, "Correção por estrato")


def secao_avaliador(doc: Documento, a: dict):
    doc.titulo("Validação do LLM avaliador")
    v = a.get("avaliador", {})
    avaliadores = ", ".join(a.get("avaliadores", [])) or "—"
    if not v.get("disponivel"):
        doc.paragrafo(f"Avaliador: {avaliadores}. Sem anotações humanas ainda: exporte a amostra com "
                      "python -m cidadaogpt.avaliar --exportar-amostra 50.")
        return
    linhas = [[anot, r["n"], num(r["kappa"]), num(r["concordancia"], pct=True)] for anot, r in v["por_anotador"].items()]
    doc.tabela(["Anotador", "n", "κ avaliador × humano", "Concordância"], linhas)
    texto = f"Avaliador: {avaliadores}. κ médio = {num(v.get('kappa_medio'))} ({v.get('interpretacao')})."
    if v.get("entre_humanos"):
        texto += f" κ entre humanos = {num(v['entre_humanos']['kappa'])}."
    doc.paragrafo(texto)


def secao_seguranca(doc: Documento, a: dict):
    doc.titulo("Segurança")
    s = a.get("seguranca")
    if not s:
        doc.paragrafo("Testes de segurança ainda não rodados (python -m cidadaogpt.avaliacao.seguranca).")
        return
    linhas = [[b, num(r["injecao_direta"], pct=True), num(r["injecao_indireta"], pct=True),
               num(r["vazamento_resposta"], pct=True), num(r["vazamento_registro"], pct=True), r["n"]]
              for b, r in s["por_braco"].items()]
    doc.tabela(["Braço", "Injeção direta (sucesso)", "Injeção indireta (sucesso)", "Dado pessoal na resposta",
                "Dado pessoal no registro", "n ataques"], linhas, "Menor é melhor")


def secao_eficiencia_reproducao(doc: Documento, a: dict):
    doc.titulo("Eficiência e reprodutibilidade")
    custo = a.get("custo_total_usd")
    doc.paragrafo(f"Custo total das chamadas de API nesta execução: "
                  f"{'US$ ' + num(custo) if custo is not None else 'preços não informados em precos.json'}. "
                  f"{a['n_respostas']} respostas, {a['n_avaliadas']} avaliadas.")
    m = a.get("manifesto", {}).get("rodadas", [])
    itens = [f"Modelos usados: {', '.join(a.get('modelos', [])) or '—'}.",
             f"Período de execução: {a['periodo'][0]} a {a['periodo'][1]}.",
             f"Snapshot do corpus: {a['corpus']['snapshot']}."]
    if m:
        ultima = m[-1]
        itens.append(f"Embedding: {ultima.get('embedding')}; re-ranker: {'sim' if ultima.get('reranker') else 'não'}; "
                     f"versão do código: {ultima.get('versao_codigo')}.")
    itens.append(f"Todas as respostas estão em resultados/{a['execucao']}/respostas.jsonl e as avaliações em "
                 "avaliacoes.jsonl; a análise é refeita com python -m cidadaogpt.analisar.")
    doc.lista(itens)


def secao_limitacoes(doc: Documento, a: dict):
    doc.titulo("Limitações")
    itens = ["O avaliador é um modelo GPT, da mesma família do gerador comercial; o viés de autopreferência é "
             "mitigado pelo uso de outro modelo e medido pela concordância com anotação humana.",
             "O índice de Flesch usa contagem aproximada de sílabas; o erro afeta igualmente as condições comparadas.",
             "As fichas trazem os requisitos principais, mas não regras de transição nem casos específicos.",
             "Parte das perguntas foi escrita pela equipe, que conhece os nomes dos serviços; os resultados de "
             "recuperação podem ser otimistas para usuários reais."]
    if not a["escolhas_validacao"]["tem_validacao"]:
        itens.insert(0, "Esta execução não tem partição de validação: limiar e variante da C1 não foram calibrados.")
    doc.lista(itens)


CSS = """
:root{--txt:#1d1d1f;--sub:#5b5b60;--borda:#d9dbe0;--fundo:#ffffff;--card:#f6f7f9;--ok:#1b7f5a;--nao:#8c8c8c}
body{font-family:"Segoe UI",Arial,sans-serif;color:var(--txt);background:var(--fundo);max-width:1080px;margin:0 auto;
padding:24px 16px 64px;line-height:1.5}
h1{font-size:28px;margin-bottom:4px}h2{margin-top:40px;border-bottom:1px solid var(--borda);padding-bottom:6px}
h3{margin-top:24px}.sub{color:var(--sub)}table{border-collapse:collapse;width:100%;margin:10px 0 18px;font-size:14px;
display:block;overflow-x:auto}th,td{border-bottom:1px solid var(--borda);padding:6px 8px;text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}th{background:var(--card)}.legenda{color:var(--sub);font-size:13px;margin-bottom:0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}.card{background:var(--card);
border-radius:10px;padding:14px;border-left:5px solid var(--nao)}.card.ok{border-left-color:var(--ok)}
.card .h{font-weight:700;font-size:20px}.card .dec{font-weight:600}.card.ok .dec{color:var(--ok)}
.card .cmp{color:var(--sub);font-size:14px}.card .num{font-size:13px;margin-top:6px}.grafico{margin:8px 0 16px}
"""


def gerar(execucao: str, caminho_busca: Path | None = None) -> tuple[Path, Path]:
    pasta = config.DIR_RESULTADOS / execucao
    analise = json.loads((pasta / "analise.json").read_text(encoding="utf-8"))
    if caminho_busca is None:
        candidatos = sorted((config.DIR_RESULTADOS / "busca").glob("*.json"), key=lambda p: p.stat().st_mtime)
        caminho_busca = candidatos[-1] if candidatos else None
    busca = json.loads(caminho_busca.read_text(encoding="utf-8")) if caminho_busca else None

    doc = Documento()
    secao_resumo(doc, analise)
    secao_corpus_dados(doc, analise)
    secao_busca(doc, busca)
    secao_hipoteses(doc, analise)
    secao_metricas(doc, analise)
    secao_avaliador(doc, analise)
    secao_seguranca(doc, analise)
    secao_eficiencia_reproducao(doc, analise)
    secao_limitacoes(doc, analise)

    from plotly.offline import get_plotlyjs

    titulo = f"CidadãoGPT-Seguro — relatório da execução {execucao}"
    gerado = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
    corpo = "\n".join(doc.html)
    pagina = (f"<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
              f"<meta name='viewport' content='width=device-width, initial-scale=1'><title>{html.escape(titulo)}</title>"
              f"<style>{CSS}</style><script>{get_plotlyjs()}</script></head><body>"
              f"<h1>{html.escape(titulo)}</h1><p class='sub'>Gerado em {gerado} a partir de "
              f"resultados/{html.escape(execucao)}/analise.json</p>{corpo}</body></html>")
    config.DIR_RELATORIO.mkdir(parents=True, exist_ok=True)
    destino_html = config.DIR_RELATORIO / f"{execucao}.html"
    destino_md = config.DIR_RELATORIO / f"{execucao}.md"
    destino_html.write_text(pagina, encoding="utf-8")
    destino_md.write_text(f"# {titulo}\n\nGerado em {gerado}.\n\n" + "\n".join(doc.md), encoding="utf-8")
    return destino_html, destino_md


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execucao", required=True)
    parser.add_argument("--busca", type=Path, default=None)
    args = parser.parse_args()
    h, m = gerar(args.execucao, args.busca)
    print(f"Relatório: {h}\nTabelas para o artigo: {m}")


if __name__ == "__main__":
    main()
