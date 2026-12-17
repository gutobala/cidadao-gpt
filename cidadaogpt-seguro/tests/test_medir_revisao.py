from cidadaogpt.ajuste.medir_revisao import casos_revisados, resumir


def test_so_os_revisados_com_os_problemas_da_cove():
    checagens = [{"afirmacao": "a", "veredito": "sustentada"}, {"afirmacao": "b", "veredito": "nao_encontrada"},
                 {"afirmacao": "c", "veredito": "contradita"}]
    respostas = [{"pergunta_id": "p1", "revisada": True, "verificacao": {"checagens": checagens}},
                 {"pergunta_id": "p2", "revisada": False, "verificacao": None}]
    [caso] = casos_revisados(respostas, {"p1": {"tem_resposta": True}, "p2": {"tem_resposta": False}})
    assert caso["tem_resposta"] is True and [p["afirmacao"] for p in caso["problemas"]] == ["b", "c"]


def test_resumo_separa_com_e_sem_resposta():
    regs = [{"versao": "epoca-2", "tem_resposta": True, "responde": False},
            {"versao": "epoca-2", "tem_resposta": True, "responde": True},
            {"versao": "epoca-2", "tem_resposta": False, "responde": False}]
    assert resumir(regs) == {"epoca-2": {"recusou_com_resposta": 1, "com_resposta": 2,
                                         "recusou_sem_resposta": 1, "sem_resposta": 1}}


def test_revisao_sem_recusa_nao_pede_nem_aceita_recusa():
    from cidadaogpt.geracao import REVISAO, REVISAO_SEM_RECUSA, revisar
    from conftest import LLMRoteiro

    trechos = [{"servico_id": "10", "texto": "Peça pelo app.", "ultima_modificacao": "2026-11-01"}]
    problemas = [{"afirmacao": "em até 120 dias", "veredito": "nao_encontrada", "resposta_verificacao": "não consta"}]
    llm = LLMRoteiro(responde=False)
    assert revisar(llm, "como peço?", trechos, "rascunho", problemas).responde is False
    assert REVISAO in llm.chamadas[-1][0]
    g = revisar(llm, "como peço?", trechos, "rascunho", problemas, pode_recusar=False)
    assert g.responde is True and g.servicos_usados == ["10"]
    assert REVISAO_SEM_RECUSA in llm.chamadas[-1][0] and REVISAO not in llm.chamadas[-1][0]


def test_resumo_deixa_os_erros_de_fora():
    regs = [{"versao": "v", "tem_resposta": True, "responde": True, "disfarcada": True},
            {"versao": "v", "tem_resposta": True, "erro": "ValueError: sem JSON"}]
    r = resumir(regs)["v"]
    assert r["com_resposta"] == 1 and r["disfarcada_com_resposta"] == 1 and r["erros"] == 1
