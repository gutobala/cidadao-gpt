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


def _perguntas_llm():
    base = {"origem": "llm", "autor": "GPT"}
    return [
        {**base, "base_id": "g01", "estrato": "formal", "pergunta": "Como peço o seguro-desemprego?",
         "servicos": ["1045"], "fatos": ["pelo app", "é gratuito"], "tem_resposta": True},
        {**base, "base_id": "g01", "estrato": "informal", "pergunta": "fui mandado embora, e agora",
         "servicos": ["1045"], "fatos": ["pelo app", "é gratuito"], "tem_resposta": True},
        {**base, "base_id": "g02", "estrato": "formal", "pergunta": "Como parcelo o IPVA?",
         "servicos": [], "fatos": [], "tem_resposta": False},
        {**base, "base_id": "g02", "estrato": "informal", "pergunta": "tem como parcelar o ipva",
         "servicos": [], "fatos": [], "tem_resposta": False},
    ]


def test_planilha_de_revisao_tem_uma_linha_por_pergunta_base(tmp_path):
    from cidadaogpt.dados.perguntas import ABA_REVISAO, COL_DECISAO, LINHA_CABECALHO_REVISAO, escrever_revisao

    destino = tmp_path / "revisao.xlsx"
    escrever_revisao(_perguntas_llm(), destino, SERVICOS)
    aba = load_workbook(destino)[ABA_REVISAO]
    linhas = [r for r in aba.iter_rows(min_row=LINHA_CABECALHO_REVISAO + 1, values_only=True) if r[0]]
    assert [r[:4] for r in linhas] == [
        ("g01", "Sim", "Como peço o seguro-desemprego?", "fui mandado embora, e agora"),
        ("g02", "Não", "Como parcelo o IPVA?", "tem como parcelar o ipva")]
    assert linhas[0][4] == "1045 – Solicitar o Seguro-Desemprego" and linhas[0][5] == "https://gov.br/seguro"
    assert linhas[0][6] == "1. pelo app\n2. é gratuito" and linhas[1][6] == "—"
    assert aba.cell(row=LINHA_CABECALHO_REVISAO, column=COL_DECISAO).value == "Decisão"
    formulas = {dv.formula1 for dv in aba.data_validations.dataValidation}
    assert '"Aceitar,Corrigir,Descartar"' in formulas and '"Sim,Não,Não se aplica"' in formulas


def test_kappa_le_as_planilhas_de_revisao(tmp_path):
    from cidadaogpt.dados.perguntas import ABA_REVISAO, COL_DECISAO, LINHA_CABECALHO_REVISAO, escrever_revisao, \
        kappa_revisao

    perguntas = _perguntas_llm() + [{**q, "base_id": b} for b in ("g03", "g04") for q in _perguntas_llm()[:2]]
    arquivos = []
    for nome, decisoes in (("ana", ["Aceitar", "Descartar", "Aceitar", "Corrigir"]),
                           ("bia", ["Aceitar", "Descartar", "Corrigir", None])):   # g04 sem decisão: fica de fora
        caminho = tmp_path / f"revisao_{nome}.xlsx"
        escrever_revisao(perguntas, caminho, SERVICOS)
        wb = load_workbook(caminho)
        for i, d in enumerate(decisoes):
            wb[ABA_REVISAO].cell(row=LINHA_CABECALHO_REVISAO + 1 + i, column=COL_DECISAO, value=d)
        wb.save(caminho)
        arquivos.append(caminho)
    r = kappa_revisao(arquivos)
    assert r["n"] == 3
    # concordam em 2 de 3; κ = (2/3 - 3/9) / (1 - 3/9) = 0,5
    assert r["kappa"] == pytest.approx(0.5)


def test_particao_estavel_ao_descartar_perguntas():
    """Descartar perguntas na revisão não muda a partição das que ficam."""
    def base(i):
        return {"base_id": f"p{i:03d}", "estrato": "formal", "tem_resposta": True}

    todas = {p["base_id"]: p["particao"] for p in dividir([base(i) for i in range(200)])}
    restantes = {p["base_id"]: p["particao"] for p in dividir([base(i) for i in range(200) if i % 3])}
    assert all(todas[b] == particao for b, particao in restantes.items())
    assert 0.1 < sum(v == "validacao" for v in todas.values()) / len(todas) < 0.3
    versoes = dividir([{**base(7), "estrato": e} for e in ("formal", "informal", "ruido")])
    assert len({p["particao"] for p in versoes}) == 1


def test_aplicar_cortes_tira_e_encurta_pelo_texto(tmp_path):
    import pytest

    from cidadaogpt.dados.perguntas import aplicar_cortes

    cortes = tmp_path / "cortes.csv"
    cortes.write_text("base_id;fato;acao;novo_texto;regra;motivo\n"
                      "b1;o pedido é gratuito;cortar;;1;custo\n"
                      "b1;exige renda, e é gratuito;encurtar;exige renda;3;junta\n", encoding="utf-8-sig")
    perguntas = [{"base_id": "b1", "estrato": e, "fatos": ["pede no Meu INSS", "o pedido é gratuito",
                                                           "exige renda, e é gratuito"]} for e in ("formal", "informal")]
    perguntas.append({"base_id": "b2", "estrato": "formal", "fatos": ["o pedido é gratuito"]})
    saida = aplicar_cortes(perguntas, cortes)
    assert [p["fatos"] for p in saida] == [["pede no Meu INSS", "exige renda"]] * 2 + [["o pedido é gratuito"]]
    assert perguntas[0]["fatos"][1] == "o pedido é gratuito"  # não altera a entrada
    with pytest.raises(ValueError):
        aplicar_cortes([perguntas[2]], cortes)  # corte que não acha o fato é erro
