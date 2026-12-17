from cidadaogpt.ajuste.medir_recusas import classificar, resumir

COM = {"tem_resposta": True, "servicos": ["10"]}
SEM = {"tem_resposta": False, "servicos": []}


def test_recusar_com_a_ficha_certa_e_recusa_indevida_e_sem_ela_e_acerto():
    assert classificar(COM, ["10", "20", "30"], False) == "com a ficha certa: recusou"
    assert classificar(COM, ["20", "30", "40"], False) == "sem a ficha certa: recusou"
    assert classificar(COM, ["30", "10"], True) == "com a ficha certa: respondeu"
    assert classificar(SEM, ["10"], False) == "sem resposta: recusou"
    assert classificar(SEM, ["10"], True) == "sem resposta: respondeu"
    assert classificar(COM, ["10"], None) == "erro"


def test_resumo_conta_so_as_perguntas_com_a_ficha_certa_na_recusa_indevida():
    regs = [{"versao": "base", "situacao": s} for s in
            ["com a ficha certa: recusou", "com a ficha certa: respondeu", "com a ficha certa: respondeu",
             "com a ficha certa: respondeu", "sem a ficha certa: recusou", "sem resposta: recusou",
             "sem resposta: respondeu", "erro"]]
    r = resumir(regs)["base"]
    assert r["recusa_indevida"] == 0.25
    assert r["recusa_sem_resposta"] == 0.5
    assert r["erros"] == 1 and r["n"] == 8
