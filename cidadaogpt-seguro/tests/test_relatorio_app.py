"""Análise → relatório → tela, sobre o experimento sintético, numa pasta temporária."""

import json

import pytest
from test_avaliacao import _sintetico

from cidadaogpt import config


@pytest.fixture
def execucao_sintetica(tmp_path, monkeypatch):
    perguntas, respostas, avaliacoes = _sintetico()
    resultados = tmp_path / "resultados"
    pasta = resultados / "sintetica"
    pasta.mkdir(parents=True)
    escrever = lambda caminho, linhas: caminho.write_text(
        "\n".join(json.dumps(l, ensure_ascii=False) for l in linhas) + "\n", encoding="utf-8")
    escrever(pasta / "respostas.jsonl", respostas)
    escrever(pasta / "avaliacoes.jsonl", avaliacoes)
    caminho_perguntas = tmp_path / "perguntas.jsonl"
    escrever(caminho_perguntas, perguntas)
    humanas = [{"registro_id": a["registro_id"], "anotador": anot, "correta": a["correta"] if i % 7 else not a["correta"]}
               for anot in ("ana", "bruno") for i, a in enumerate(avaliacoes[:50])]
    escrever(tmp_path / "anotacoes.jsonl", humanas)
    monkeypatch.setattr(config, "DIR_RESULTADOS", resultados)
    monkeypatch.setattr(config, "DIR_RELATORIO", tmp_path / "relatorio")
    monkeypatch.setattr(config, "PERGUNTAS", caminho_perguntas)
    monkeypatch.setattr(config, "ANOTACOES_HUMANAS", tmp_path / "anotacoes.jsonl")
    return pasta, caminho_perguntas


def test_analise_e_relatorio(execucao_sintetica):
    from cidadaogpt.analisar import analisar
    from cidadaogpt.relatorio import gerar

    pasta, perguntas = execucao_sintetica
    a = analisar(pasta, perguntas)
    assert a["escolhas_validacao"]["tem_validacao"]
    assert a["hipoteses"]["H1"]["decisao"] == "apoiada"
    assert a["avaliador"]["kappa_medio"] > 0.5
    (pasta / "analise.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
    html_path, md_path = gerar("sintetica")
    html = html_path.read_text(encoding="utf-8")
    assert "H1" in html and "Curva risco-cobertura" in html and "plotly" in html.lower()
    md = md_path.read_text(encoding="utf-8")
    assert "| Hipótese |" in md and "Holm" in md


def test_tela_abre_sem_erros(execucao_sintetica):
    from streamlit.testing.v1 import AppTest

    from cidadaogpt.analisar import analisar

    pasta, perguntas = execucao_sintetica
    (pasta / "analise.json").write_text(json.dumps(analisar(pasta, perguntas), ensure_ascii=False), encoding="utf-8")
    at = AppTest.from_file(str(config.RAIZ / "app" / "app.py"), default_timeout=120).run()
    assert not at.exception, at.exception
    assert len(at.tabs) == 4
    assert any("H1" in m.label for m in at.metric)  # aba Resultados preenchida
