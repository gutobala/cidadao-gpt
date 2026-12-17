from cidadaogpt.ajuste.negativos_dificeis import RECUSA, aprovados, escolher_candidatos, sorteado, vizinhas
from cidadaogpt.ajuste.treinar_qlora import com_ruido, montar_exemplos


def _par(pid, sid="10", responde=True):
    return {"id": pid, "servico_id": sid, "pergunta": f"pergunta {pid}", "resposta": "r", "responde": responde}


def test_vizinhas_tira_o_servico_do_par_e_fica_com_as_tres_primeiras():
    assert vizinhas(["10", "20", "20", "10", "30", "40", "50"], "10") == ["20", "30", "40"]


def test_candidatos_todos_da_validacao_e_uma_fracao_estavel_do_treino():
    pares = [_par(f"{i}-0") for i in range(400)] + [_par("7-1-neg", responde=False), _par("900-0", responde=False)]
    candidatos = escolher_candidatos(pares, validacao={"0-0", "1-0", "900-0"})
    ids = {c["par"] for c in candidatos}
    assert {"0-0", "1-0"} <= ids and "900-0" not in ids and "7-1-neg" not in ids
    do_treino = [c for c in candidatos if c["conjunto"] == "treino"]
    assert 60 < len(do_treino) < 140  # ~1/4 de 398
    assert all(sorteado(c["par"]) for c in do_treino)
    assert all(c["id"] == c["par"] + "-dif" for c in candidatos)


def test_so_vira_recusa_o_que_o_juiz_julgou_sem_resposta_e_a_revisao_nao_reprovou():
    candidatos = [{"id": f"{i}-0-dif", "par": f"{i}-0", "servico_da_pergunta": "10", "pergunta": "p",
                   "conjunto": "treino", "fichas": ["20", "30", "40"]} for i in range(4)]
    julgamentos = {"0-0-dif": {"responde": False}, "1-0-dif": {"responde": True}, "3-0-dif": {"responde": False}}
    saida = aprovados(candidatos, julgamentos, reprovados_revisao={"3-0-dif"})
    assert [n["id"] for n in saida] == ["0-0-dif"]
    assert saida[0]["responde"] is False and saida[0]["resposta"] == RECUSA and saida[0]["fichas"] == ["20", "30", "40"]


def test_recusa_dificil_traz_as_fichas_vizinhas_e_segue_o_ruido_do_par():
    trechos = [{"trecho_id": f"{s}-0", "servico_id": s, "nome": f"Serviço {s}", "orgao_sigla": "INSS",
                "texto": f"Serviço: Serviço {s} — INSS\nTexto do serviço {s}.", "url": None, "ultima_modificacao": None}
               for s in ("10", "20", "30", "40")]
    dificil = {"id": "10-0-dif", "servico_id": "20", "servico_da_pergunta": "10", "pergunta": "Como pedir o benefício?",
               "resposta": RECUSA, "responde": False, "fichas": ["20", "30", "40"]}
    [ex] = montar_exemplos([dificil], trechos)
    contexto = ex["prompt"][1]["content"]
    assert all(f'servico_id="{s}"' in contexto for s in ("20", "30", "40")) and 'servico_id="10"' not in contexto
    assert '"responde": false' in ex["completion"][0]["content"]
    par = {**dificil, "id": "10-0", "responde": True}
    com, _ = com_ruido([par, dificil], fracao=1.0)
    sem, _ = com_ruido([par, dificil], fracao=0.0)
    assert com[0]["pergunta"] == com[1]["pergunta"] != par["pergunta"] and sem[1]["pergunta"] == par["pergunta"]
