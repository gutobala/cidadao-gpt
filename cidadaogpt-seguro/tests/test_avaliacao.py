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
