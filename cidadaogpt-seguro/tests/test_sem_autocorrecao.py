import json

from cidadaogpt.avaliacao import sem_autocorrecao as sa

LIMIAR = {"recuperacao": 0.5, "verificacao": 0.6}


def _reg(i, cond, pid, revisada, respondeu, conf_v=0.8, conf_r=0.7):
    return {"id": i, "condicao": cond, "reescrita": True, "pergunta_id": pid, "revisada": revisada,
            "respondeu": respondeu, "resposta": f"final {i}" if respondeu else "", "rascunho": f"rascunho {i}",
            "conf_verificacao": conf_v, "conf_recuperacao": conf_r, "recuperados": [], "chamadas": []}


PERGUNTAS = [{"id": "p1", "base_id": "p1", "particao": "teste", "tem_resposta": True, "fatos": ["x"], "servicos": []},
             {"id": "p2", "base_id": "p2", "particao": "teste", "tem_resposta": True, "fatos": ["x"], "servicos": []},
             {"id": "p3", "base_id": "p3", "particao": "teste", "tem_resposta": False, "fatos": [], "servicos": []}]


def test_variante_troca_so_os_revisados_da_c4():
    revisado = _reg("a", "C4", "p1", True, False)
    v = sa.variante(revisado)
    assert v["id"] == "a-rascunho" and v["resposta"] == "rascunho a" and v["respondeu"] and not v["revisada"]
    assert sa.variante(_reg("b", "C4", "p1", False, True)) == _reg("b", "C4", "p1", False, True)
    assert sa.variante(_reg("c", "C3", "p1", True, True))["id"] == "c"  # a C3 não muda


def test_julga_so_rascunhos_que_passam_no_limiar_e_tem_resposta():
    respostas = [_reg("a", "C4", "p1", True, False),                 # recusou na revisão: julga o rascunho
                 _reg("b", "C4", "p2", True, True, conf_v=0.4),      # abaixo do limiar: vira abstenção
                 _reg("c", "C4", "p3", True, True),                  # sem resposta na base: erro sem julgar
                 _reg("d", "C4-base", "p2", True, True),             # respondeu revisado: rascunho (+ final)
                 _reg("e", "C3", "p1", True, True)]                  # C3 fica de fora
    ids = [r["id"] for r in sa.a_julgar(respostas, PERGUNTAS, LIMIAR, feitos=set())]
    assert ids == ["a-rascunho", "d-rascunho"]
    ids = [r["id"] for r in sa.a_julgar(respostas, PERGUNTAS, LIMIAR, feitos={"a-rascunho"}, finais_tambem=True)]
    assert ids == ["d-rascunho", "d"]


def test_tabela_e_comparacao(tmp_path):
    respostas = [_reg("a", "C4", "p1", True, False), _reg("b", "C4", "p2", False, True),
                 _reg("c", "C4", "p3", True, True)]
    (tmp_path / "respostas.jsonl").write_text("\n".join(json.dumps(r) for r in respostas), encoding="utf-8")
    av = [{"registro_id": "a-rascunho", "correta": True, "fatos": [{"fato": "x", "status": "presente"}]},
          {"registro_id": "b", "correta": True, "fatos": [{"fato": "x", "status": "presente"}]}]
    (tmp_path / sa.ARQUIVO).write_text("\n".join(json.dumps(a) for a in av), encoding="utf-8")
    df = sa.tabela(tmp_path, PERGUNTAS, LIMIAR)
    orig = df[df.braco == "C4"].set_index("pergunta_id")
    var = df[df.braco == "C4" + sa.SUFIXO].set_index("pergunta_id")
    assert not orig.loc["p1", "acerto"] and var.loc["p1", "acerto"]      # o rascunho recupera a p1
    assert orig.loc["p2", "acerto"] and var.loc["p2", "acerto"]          # não revisada: igual
    assert orig.loc["p3", "incorreta"] and var.loc["p3", "incorreta"]    # sem resposta e respondeu: erro nas duas
    so = sa.tabela(tmp_path, PERGUNTAS, LIMIAR, so_revisadas=True)
    assert set(so.pergunta_id) == {"p1", "p3"}
    assert sa.comparar(df)["C4"]["correcao"]["disponivel"]
