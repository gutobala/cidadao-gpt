import json

from cidadaogpt.ajuste.treinar_qlora import (ORCAMENTO_CONTEXTO, com_ruido, montar_exemplos, perda_por_epoca, preparar_pares, reprovados,
                                             salvar_epoca)


def _trechos():
    temas = {"1": "seguro-desemprego demissão sem justa causa", "2": "aposentadoria por idade contribuição",
             "3": "auxílio-doença perícia médica", "4": "salário-maternidade parto adoção",
             "5": "pensão por morte dependentes", "6": "cadastro único CRAS"}
    orgaos = {"1": "MTE", "2": "INSS", "3": "INSS", "4": "INSS", "5": "INSS", "6": "MDS"}
    trechos = []
    for sid, tema in temas.items():
        for n, secao in enumerate(["visao_geral", "etapa", "etapa", "etapa", "etapa"]):
            trechos.append({"trecho_id": f"{sid}-{n}", "servico_id": sid, "orgao_sigla": orgaos[sid], "secao": secao, "titulo": f"Serviço {sid}",
                            "texto": f"Serviço: Serviço {sid} — INSS\n{tema} parte {n} do serviço {sid}",
                            "ultima_modificacao": "2026-11-01"})
    return trechos


def _contexto(exemplo):
    return exemplo["prompt"][1]["content"]


def test_contexto_traz_o_servico_inteiro_e_a_etapa_final():
    par = {"servico_id": "1", "pergunta": "fui demitido sem justa causa", "resposta": "...", "responde": True}
    for entrega in ("fichas", "trechos"):
        ex = montar_exemplos([par], _trechos(), entrega=entrega)[0]
        assert "parte 4 do serviço 1" in _contexto(ex), entrega
        assert json.loads(ex["completion"][0]["content"])["servicos_usados"] == ["1"]


def test_fichas_traz_tres_servicos_e_distratores_parecidos():
    par = {"servico_id": "2", "pergunta": "aposentadoria e auxílio-doença", "resposta": "...", "responde": True}
    texto = _contexto(montar_exemplos([par], _trechos(), entrega="fichas", k_servicos=3)[0])
    assert texto.count("<trecho ") == 3
    assert "serviço 3" in texto  # o mais parecido pelo BM25 entra como distrator


def test_negativo_so_traz_servicos_de_outro_orgao():
    """Na revisão humana, um negativo com outra ficha do mesmo órgão ainda respondia à pergunta."""
    par = {"servico_id": "3", "servico_da_pergunta": "2", "pergunta": "aposentadoria por idade",
           "resposta": "Não encontrei essa informação nas Cartas de Serviços consultadas.", "responde": False}
    for semente in range(20):
        texto = _contexto(montar_exemplos([par], _trechos(), semente=semente, entrega="fichas")[0])
        assert not any(f"serviço {s}" in texto for s in ("2", "3", "4", "5")), semente  # todos do INSS
        assert "serviço 1" in texto and "serviço 6" in texto


def test_reprovados_na_revisao(tmp_path):
    csv = tmp_path / "revisao.csv"
    csv.write_text("id;servico_id;pergunta;resposta;aprovado (s/n);observacao\n"
                   "1-0;1;p;r;s;\n1-1;1;p;r;N;falta documento\n2-0-neg;3;p;r;n;\n2-1;2;p;r;;\n",
                   encoding="utf-8-sig")
    assert reprovados(csv) == {"1-1", "2-0-neg"}
    assert reprovados(tmp_path / "nao_existe.csv") == set()


def test_distrator_que_nao_cabe_fica_de_fora():
    trechos = _trechos()
    for t in trechos:
        if t["servico_id"] == "3":
            t["texto"] += " x" * ORCAMENTO_CONTEXTO
    par = {"servico_id": "2", "pergunta": "aposentadoria e auxílio-doença", "resposta": "...", "responde": True}
    texto = _contexto(montar_exemplos([par], trechos, entrega="fichas")[0])
    assert "serviço 3" not in texto and "parte 4 do serviço 2" in texto


def test_recusa_disfarcada_vira_recusa():
    pares = [{"id": "a", "responde": True, "resposta": "As Cartas de Serviços consultadas não trazem essa "
              "informação. Ligue 135."},
             {"id": "b", "responde": True, "resposta": "Você precisa de CPF e senha. As Cartas não trazem outros "
              "documentos."},
             {"id": "c", "responde": True, "resposta": "Faltou documento."}]
    prontos, n = preparar_pares(pares, fora={"c"})
    assert n == 1 and [(p["id"], p["responde"]) for p in prontos] == [("a", False), ("b", True)]
    assert pares[0]["responde"] is True  # não altera os pares originais


def test_um_terco_das_perguntas_com_ruido_e_o_negativo_segue_o_par():
    pares = [{"id": f"{i}-0", "pergunta": "Como você solicita a certidão de tempo de contribuição?"}
             for i in range(300)]
    pares.append({"id": "7-0-neg", "pergunta": pares[7]["pergunta"]})
    saida, n = com_ruido(pares)
    assert 80 <= n <= 120
    assert saida[-1]["pergunta"] == saida[7]["pergunta"]
    assert com_ruido(pares)[0] == saida  # estável
    mudadas = [p for p, q in zip(saida, pares) if p["pergunta"] != q["pergunta"]]
    assert mudadas and all(p["pergunta"].islower() for p in mudadas)
    assert pares[0]["pergunta"].startswith("Como")  # não altera os originais


def test_instrucoes_do_treino_sao_as_que_o_modelo_local_recebe_na_c4():
    """O LocalLLM acrescenta às instruções o pedido de JSON; o exemplo de treino precisa trazer o mesmo texto."""
    from cidadaogpt.geracao import gerar_com_trechos
    from cidadaogpt.llm import Saida, instrucoes_locais

    recebido = {}

    class Captura:
        def gerar(self, instrucoes, entrada, *, esquema=None, max_tokens=1200):
            recebido["sistema"] = instrucoes_locais(instrucoes, esquema)
            return Saida(texto='{"resposta": "ok", "responde": true, "servicos_usados": ["1"]}', modelo="falso", tokens_entrada=0, tokens_saida=0, latencia_s=0.0)

    trechos = _trechos()
    gerar_com_trechos(Captura(), "fui demitido", trechos[:5])
    par = {"servico_id": "1", "pergunta": "fui demitido", "resposta": "...", "responde": True}
    ex = montar_exemplos([par], trechos)[0]
    assert ex["prompt"][0]["content"] == recebido["sistema"]
    assert "objeto JSON válido" in recebido["sistema"]


def test_guarda_o_adaptador_de_cada_epoca_menos_a_ultima(tmp_path):
    salvos = []

    class ModeloFalso:
        def save_pretrained(self, pasta):
            salvos.append(pasta)

    # 2 épocas de 186 passos: fim da 1ª no passo 186, fim da 2ª (o adaptador final) no 372
    assert salvar_epoca(ModeloFalso(), 1.0, 186, 372, str(tmp_path)) == tmp_path / "epoca-1"
    assert salvar_epoca(ModeloFalso(), 2.0, 372, 372, str(tmp_path)) is None
    assert salvos == [str(tmp_path / "epoca-1")]


def test_perda_de_treino_por_epoca_ignora_avaliacao_e_vale_em_treino_retomado():
    historico = [{"loss": 0.9, "epoch": 0.05, "step": 10}, {"loss": 0.3, "epoch": 0.97, "step": 180},
                 {"eval_loss": 0.31, "epoch": 1.0, "step": 186},
                 {"loss": 0.2, "epoch": 1.6, "step": 300}, {"loss": 0.4, "epoch": 1.99, "step": 370},
                 {"train_loss": 0.04, "epoch": 2.0, "step": 372}]
    assert perda_por_epoca(historico) == {1: 0.6, 2: 0.30000000000000004}
