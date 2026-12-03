"""Planilha da equipe: o modelo gerado é lido de volta corretamente pelo importador."""

import pytest
from openpyxl import load_workbook

from cidadaogpt.dados.perguntas import (ABA_PERGUNTAS, ABA_SERVICOS, CELULA_NOME, PRIMEIRA_LINHA, _apelido,
                                        completar_ruido, dividir, escrever_modelo, ler_planilha)

SERVICOS = [
    {"id": "https://x/1045", "nome": "Solicitar o Seguro-Desemprego",
     "orgao": {"nomeOrgao": "Ministério do Trabalho e Emprego (MTE)"},
     "nomesPopulares": {"item": [{"item": "seguro desemprego"}]}, "url": "https://gov.br/seguro"},
    {"id": "https://x/61", "nome": "Sacar o FGTS", "orgao": {"nomeOrgao": "Caixa Econômica Federal (CAIXA)"},
     "url": "https://gov.br/fgts"},
]


@pytest.fixture
def modelo(tmp_path):
    caminho = tmp_path / "modelo.xlsx"
    escrever_modelo(caminho, SERVICOS)
    return caminho


def test_modelo_tem_lista_de_servicos_e_validacoes(modelo):
    wb = load_workbook(modelo)
    assert wb.sheetnames[0] == "Instruções"
    servicos = [c.value for c in wb[ABA_SERVICOS]["A"][1:]]
    assert servicos == ["61 – Sacar o FGTS", "1045 – Solicitar o Seguro-Desemprego"]  # ordem por órgão
    formulas = {dv.formula1 for dv in wb[ABA_PERGUNTAS].data_validations.dataValidation}
    assert '"Sim,Não"' in formulas
    assert f"='{ABA_SERVICOS}'!$A$2:$A$3" in formulas


def test_planilha_preenchida_vira_perguntas(modelo, tmp_path):
    wb = load_workbook(modelo)
    p = wb[ABA_PERGUNTAS]
    p[CELULA_NOME] = "Flávia Paz"
    l1, l2, l3 = PRIMEIRA_LINHA, PRIMEIRA_LINHA + 1, PRIMEIRA_LINHA + 2
    p[f"B{l1}"], p[f"C{l1}"] = "Como solicito o seguro-desemprego?", "fui mandado embora, e agora"
    p[f"D{l1}"], p[f"E{l1}"] = "Sim", "1045 – Solicitar o Seguro-Desemprego"
    p[f"G{l1}"], p[f"H{l1}"] = "pedido pelo app Carteira de Trabalho Digital", "  é gratuito "
    p[f"B{l2}"], p[f"D{l2}"] = "Como pago o IPTU atrasado?", "Não"
    p[f"E{l2}"], p[f"G{l2}"] = "61 – Sacar o FGTS", "ignorado, porque a base não responde"
    p[f"C{l3}"] = "tem como sacar o fgts?"        # só a informal; sem "responde": decide pelo serviço
    p[f"E{l3}"], p[f"F{l3}"] = "61 – Sacar o FGTS", "1045 – Solicitar o Seguro-Desemprego"
    preenchida = tmp_path / "perguntas_flavia.xlsx"
    wb.save(preenchida)

    perguntas = ler_planilha(preenchida)
    assert [(q["base_id"], q["estrato"]) for q in perguntas] == [
        ("flavia01", "formal"), ("flavia01", "informal"), ("flavia02", "formal"), ("flavia03", "informal")]
    q1 = perguntas[0]
    assert q1["servicos"] == ["1045"] and q1["tem_resposta"]
    assert q1["fatos"] == ["pedido pelo app Carteira de Trabalho Digital", "é gratuito"]
    assert q1["autor"] == "Flávia Paz" and q1["origem"] == "equipe"
    assert perguntas[2]["tem_resposta"] is False and perguntas[2]["servicos"] == [] and perguntas[2]["fatos"] == []
    assert perguntas[3]["tem_resposta"] and perguntas[3]["servicos"] == ["61", "1045"]

    # segue o mesmo caminho do CSV: ruído gerado por regras e divisão por pergunta-base
    completas = dividir(completar_ruido(perguntas))
    assert {q["id"] for q in completas} >= {"flavia01-ruido", "flavia02-ruido", "flavia03-ruido"}


def test_planilha_sem_nome_e_recusada(modelo):
    wb = load_workbook(modelo)
    wb[ABA_PERGUNTAS][f"B{PRIMEIRA_LINHA}"] = "Como peço o BPC?"
    wb.save(modelo)
    with pytest.raises(ValueError, match="nome"):
        ler_planilha(modelo)


def test_ruido_mantem_numeros_e_tira_pontuacao():
    from cidadaogpt.dados.ruido import ruido

    for semente in range(20):
        saida = ruido("Trabalhei 5 meses, tenho 58 anos e 30 de contribuição!", semente)
        assert {"5", "58", "30"} <= set(saida.split())
        assert "," not in saida and "!" not in saida


def test_apelido():
    assert _apelido("Flávia Paz") == "flavia"
    assert _apelido("  Shênia ") == "shenia"
    assert _apelido("") == ""
