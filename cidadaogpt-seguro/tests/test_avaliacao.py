import random

import pytest

from cidadaogpt.avaliacao import estatistica as est
from cidadaogpt.avaliacao import hipoteses, metricas
from cidadaogpt.avaliacao.legibilidade import contar_silabas, flesch


@pytest.mark.parametrize("palavra,silabas", [
    ("saúde", 3), ("país", 2), ("família", 3), ("água", 2), ("leão", 2), ("coração", 3),
    ("previdência", 4), ("benefício", 4), ("poema", 3), ("quero", 2), ("você", 2), ("INSS", 1),
])
def test_silabas(palavra, silabas):
    assert contar_silabas(palavra) == silabas


def test_flesch_calculado_a_mao():
    # "Você tem direito." -> 3 palavras, 1 frase, sílabas: vo-cê(2) tem(1) di-rei-to(3) = 6
    esperado = 248.835 - 1.015 * 3 - 84.6 * (6 / 3)
    assert flesch("Você tem direito.") == pytest.approx(esperado)
    assert flesch("") is None


def test_mcnemar_exemplo():
    # 2 pares só A acerta, 8 só B acerta: p = 2 * P(X <= 2 | n=10, 0,5) = 112/1024
    a = [True] * 2 + [False] * 8 + [True] * 5
    b = [False] * 2 + [True] * 8 + [True] * 5
    r = est.mcnemar(a, b)
    assert (r["so_a"], r["so_b"]) == (2, 8)
    assert r["p"] == pytest.approx(112 / 1024)
    assert r["efeito"] == pytest.approx(6 / 15)


def test_holm():
    assert est.holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx({"a": 0.03, "b": 0.06, "c": 0.06})


def test_kappa():
    assert est.kappa([1, 1, 0, 0], [1, 0, 0, 0]) == pytest.approx(0.5)
    assert est.kappa(["s", "n"], ["s", "n"]) == 1.0


def test_bootstrap_ic_contem_a_estimativa():
    r = est.bootstrap([0] * 50, [1] * 30 + [0] * 20, n=2000)
    assert r["estimativa"] == pytest.approx(0.6)
    assert r["ic_inf"] < 0.6 < r["ic_sup"] and r["p"] < 0.01


def _sintetico():
    """Experimento sintético com efeitos conhecidos: RAG ajuda (H1), CoVe corta erros (H2),
    QLoRA melhora a legibilidade (H3) e a reescrita fecha a lacuna dos estratos (H4)."""
    rng = random.Random(1)
    perguntas, respostas, avaliacoes = [], [], []
    textos = {"facil": "Você pode pedir pelo app. É de graça. Leva até trinta dias.",
              "dificil": "A solicitação administrativa demanda apresentação documental comprobatória "
                         "concernente à elegibilidade previdenciária mediante requerimento eletrônico."}
    probs = {"C1 (zero-shot)": .30, "C2": .70, "C2 sem reescrita": .62, "C3": .68, "C3 sem reescrita": .60,
             "C4-base": .60, "C4": .60}
    for b in range(120):
        for estrato in ("formal", "informal", "ruido"):
            pid = f"b{b}-{estrato}"
            tem = b % 5 != 0
            perguntas.append({"id": pid, "base_id": f"b{b}", "estrato": estrato, "tem_resposta": tem,
                              "particao": "validacao" if b < 24 else "teste", "servicos": ["1"], "fatos": ["x"],
                              "pergunta": "?"})
            for nome, p in probs.items():
                cond = nome.split(" ")[0]
                penal = 0 if estrato == "formal" else (0.25 if "sem" in nome else 0.05)
                correta = rng.random() < p - penal
                conf = rng.uniform(.6, 1) if correta else rng.uniform(0, .7)
                respondeu = True if tem else rng.random() < (0.3 if cond in ("C3", "C4-base", "C4") else 0.8)
                rid = f"{nome}-{pid}"
                respostas.append({
                    "id": rid, "pergunta_id": pid, "condicao": cond, "reescrita": "sem" not in nome and cond != "C1",
                    "variante_c1": "zero-shot" if cond == "C1" else None, "respondeu": respondeu,
                    "resposta": textos["facil" if nome == "C4" else "dificil"], "erro": None,
                    "conf_recuperacao": None if cond == "C1" else .8,
                    "conf_verificacao": conf if cond in ("C3", "C4-base", "C4") else None,
                    "recuperados": [] if cond == "C1" else [{"servico_id": "1"}], "chamadas": [],
                    "latencia_s": 1.0, "data": "2026-12-05T10:00:00"})
                if tem and respondeu:
                    avaliacoes.append({"registro_id": rid, "correta": correta, "cobertura_fatos": float(correta),
                                       "fidelidade": 0.9 if cond != "C1" else 0.5, "avaliador": "juiz"})
    return perguntas, respostas, avaliacoes


def test_hipoteses_em_dados_sinteticos():
    perguntas, respostas, avaliacoes = _sintetico()
    df = metricas.tabela(respostas, avaliacoes, perguntas)
    val = df[df["particao"] == "validacao"]
    limiar = metricas.calibrar(val[val["braco"] == "C3"], hipoteses.MARGEM_COBERTURA)
    assert limiar["verificacao"] > 0
    teste = metricas.aplicar_limiar(df[df["particao"] == "teste"], limiar["recuperacao"], limiar["verificacao"])
    r = hipoteses.testar(teste, "C1 (zero-shot)")
    assert r["H1"]["efeito"] > 0.2 and r["H1"]["decisao"] == "apoiada"
    assert r["H2"]["efeito"] < 0
    assert r["H3"]["efeito"] > 30 and r["H3"]["nao_inferior"]
    assert r["H4"]["queda"]["estimativa"] > 0 and r["H4"]["efeito"] > 0
    assert all(r[h]["p_ajustado"] >= r[h]["p"] for h in ("H1", "H2", "H3", "H4"))

    curva = metricas.curva_risco_cobertura(teste[teste["braco"] == "C3"])
    assert curva["aurc"] is not None and curva["cobertura"][-1] <= 1
    resumo = metricas.resumo(teste, ["braco", "estrato"])
    assert {"correcao", "recusa_correta", "flesch"} <= set(resumo.columns)


def test_correcao_refeita_com_o_gabarito_atual():
    from cidadaogpt.avaliacao.metricas import pelo_gabarito_atual

    av = {"correta": False, "cobertura_fatos": 0.75, "erros_extras": [],
          "fatos": [{"fato": "a", "status": "presente"}, {"fato": "b", "status": "presente"},
                    {"fato": "c", "status": "presente"}, {"fato": "gratuito", "status": "ausente"}]}
    # o fato "gratuito" saiu do gabarito: a resposta passa a correta
    r = pelo_gabarito_atual(av, {"fatos": ["a", "b", "c"]})
    assert r["correta"] is True and r["cobertura_fatos"] == 1.0
    # um fato atual ausente continua incorreto, mesmo com outro fato de texto novo
    r = pelo_gabarito_atual(av, {"fatos": ["a", "gratuito", "texto novo"]})
    assert r["correta"] is False
    # fato de texto novo, sem julgamento, e o resto presente: fica o valor gravado
    assert pelo_gabarito_atual(av, {"fatos": ["a", "texto novo"]})["correta"] is False
    # erro extra torna incorreta
    assert pelo_gabarito_atual({**av, "erros_extras": ["x"]}, {"fatos": ["a"]})["correta"] is False
    # sem julgamento (abstenção) não muda
    assert pelo_gabarito_atual({"correta": None}, {"fatos": ["a"]}) == {"correta": None}


def test_amostra_traz_o_link_das_fichas_e_continua_importavel(tmp_path, monkeypatch):
    import csv
    import json

    from cidadaogpt import avaliar, config

    perguntas = [{"id": "p1", "pergunta": "Como peço?", "fatos": ["pelo Meu INSS"], "tem_resposta": True,
                  "servicos": ["10", "99"]}]
    resposta = {"id": "r1", "pergunta_id": "p1", "condicao": "C2", "respondeu": True, "resposta": "Pelo Meu INSS."}
    (tmp_path / "respostas.jsonl").write_text(json.dumps(resposta) + "\n", encoding="utf-8")
    trechos = {"10": [{"nome": "Pedir benefício", "url": "https://www.gov.br/pt-br/servicos/pedir"}]}

    destino = avaliar.exportar_amostra(tmp_path, perguntas, 5, trechos)
    with destino.open(encoding="utf-8-sig", newline="") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    # O serviço sem ficha no índice fica de fora, sem quebrar a exportação.
    assert linhas[0]["fichas (só para consulta)"] == "Pedir benefício: https://www.gov.br/pt-br/servicos/pedir"

    linhas[0]["correta (s/n)"] = "s"
    with destino.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=avaliar.CAMPOS_ANOTACAO, delimiter=";")
        w.writeheader()
        w.writerows(linhas)
    monkeypatch.setattr(config, "ANOTACOES_HUMANAS", tmp_path / "anotacoes.jsonl")
    assert avaliar.importar_anotacoes(destino, "teste") == 1


def test_comparar_origens_diferenca_e_grupos_por_pergunta_base():
    import pandas as pd

    from cidadaogpt.analisar import comparar_origens

    linhas = []
    for i in range(10):  # equipe: 3 versões por pergunta-base, acerta 8 de 10 bases
        for v in range(3):
            linhas.append({"braco": "C2", "origem": "equipe", "tem_resposta": True, "base_id": f"e{i}", "acerto": i < 8})
    for i in range(10):  # llm: acerta 5 de 10
        for v in range(3):
            linhas.append({"braco": "C2", "origem": "llm", "tem_resposta": True, "base_id": f"g{i}", "acerto": i < 5})
    linhas.append({"braco": "C2", "origem": "equipe", "tem_resposta": False, "base_id": "x", "acerto": False})
    r = comparar_origens(pd.DataFrame(linhas))["C2"]
    assert abs(r["estimativa"] - 0.3) < 1e-9  # 80% - 50%; a sem resposta fica fora
    assert r["n_equipe"] == 30 and r["n_llm"] == 30
    assert r["n_unidades"] == 20  # reamostra perguntas-base, não versões
    assert r["ic_inf"] < 0.3 < r["ic_sup"]
