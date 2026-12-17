import random

from cidadaogpt.ajuste.exemplos_revisao import (
    corromper, exemplo_corrigir, exemplo_recusar, frase_alheia, juntar, linhas_e_frases, montar)
from cidadaogpt.ajuste.negativos_dificeis import RECUSA
from cidadaogpt.ajuste.treinar_qlora import com_ruido, montar_exemplos
from cidadaogpt.geracao import REVISAO, entrada_revisao

RESPOSTA = ("Você pode pedir pelo Meu INSS. O prazo de análise é de 30 dias. Leve um documento com foto.\n"
            "1. Entre no Meu INSS.\n2. Escolha o serviço.")
CONTEXTO = "Pedido pelo Meu INSS. Prazo de 30 dias. Documento com foto. Entre no Meu INSS e escolha o serviço."
ALHEIA = "Empregadores precisam formalizar demissões perante o sindicato profissional da localidade."


def _trechos():
    return [{"trecho_id": f"{s}-0", "servico_id": s, "nome": f"Serviço {s}", "orgao_sigla": "INSS",
             "texto": f"Serviço: Serviço {s} — INSS\nTexto do serviço {s}.", "url": None, "ultima_modificacao": None}
            for s in ("10", "20", "30", "40")]


def test_frases_e_linhas_voltam_ao_texto():
    linhas = linhas_e_frases(RESPOSTA)
    assert linhas[0] == ["Você pode pedir pelo Meu INSS.", "O prazo de análise é de 30 dias.",
                         "Leve um documento com foto."]
    assert juntar(linhas) == RESPOSTA


def test_frase_alheia_so_quando_o_contexto_nao_tem_as_palavras():
    assert frase_alheia(ALHEIA, CONTEXTO)
    assert not frase_alheia("O pedido pelo Meu INSS tem prazo de 30 dias.", CONTEXTO)


def test_inserir_muda_so_o_rascunho():
    rascunho, alvo = linhas_e_frases(RESPOSTA), linhas_e_frases(RESPOSTA)
    p = corromper(rascunho, alvo, "inserir", random.Random(0), CONTEXTO, [ALHEIA])
    assert p["afirmacao"] == ALHEIA and p["veredito"] == "nao_encontrada"
    assert ALHEIA in juntar(rascunho) and juntar(alvo) == RESPOSTA
    assert not juntar(rascunho).startswith(ALHEIA)  # nunca antes da primeira frase


def test_numero_trocado_e_contradito_pela_frase_original():
    rascunho, alvo = linhas_e_frases(RESPOSTA), linhas_e_frases(RESPOSTA)
    p = corromper(rascunho, alvo, "numero", random.Random(0), CONTEXTO, [])
    assert p["veredito"] == "contradita" and p["resposta_verificacao"] == "O prazo de análise é de 30 dias."
    assert p["afirmacao"] in juntar(rascunho) and "30 dias" not in p["afirmacao"] and juntar(alvo) == RESPOSTA


def test_remover_tira_do_alvo_uma_frase_que_nao_e_a_primeira_nem_de_lista():
    for semente in range(20):
        rascunho, alvo = linhas_e_frases(RESPOSTA), linhas_e_frases(RESPOSTA)
        p = corromper(rascunho, alvo, "remover", random.Random(semente), CONTEXTO, [])
        assert juntar(rascunho) == RESPOSTA
        assert p["afirmacao"] in ("O prazo de análise é de 30 dias.", "Leve um documento com foto.")
        assert p["afirmacao"] not in juntar(alvo) and juntar(alvo).startswith("Você pode pedir pelo Meu INSS.")


def test_remover_nao_se_aplica_a_resposta_curta():
    linhas = linhas_e_frases("Sim. Peça pelo Meu INSS.")
    assert corromper(linhas, linhas_e_frases("Sim. Peça pelo Meu INSS."), "remover", random.Random(0), "", []) is None


def test_exemplo_corrigir_responde_com_o_alvo_sem_os_problemas():
    par = {"id": "10-0", "servico_id": "10", "pergunta": "Como peço?", "resposta": RESPOSTA, "responde": True}
    e = exemplo_corrigir(par, random.Random(1), CONTEXTO, [ALHEIA], ["inserir", "numero", "remover"])
    assert e["id"] == "10-0-rev" and e["responde"] is True and e["rascunho"] != e["resposta"]
    assert e["tipo"].startswith("inserir") or "inserir" in e["tipo"]
    assert ALHEIA not in e["resposta"]


def test_exemplo_recusar_lista_as_frases_e_recusa():
    negativo = {"id": "10-0-dif", "servico_da_pergunta": "10", "pergunta": "Como peço?", "fichas": ["20", "30", "40"]}
    par = {"id": "10-0", "servico_id": "10", "resposta": "Sim. " + RESPOSTA}
    e = exemplo_recusar(negativo, par, random.Random(0))
    assert e["responde"] is False and e["resposta"] == RECUSA and e["fichas"] == ["20", "30", "40"]
    assert e["rascunho"] == par["resposta"] and "Sim." not in [p["afirmacao"] for p in e["problemas"]]
    assert all(p["veredito"] == "nao_encontrada" for p in e["problemas"])


def test_montar_usa_so_pares_de_treino_respondidos():
    pares = [{"id": f"{s}-{i}", "servico_id": s, "pergunta": f"Como peço o serviço {s}?", "resposta": RESPOSTA,
              "responde": True} for s in ("10", "20", "30", "40") for i in range(3)]
    pares.append({"id": "10-9-neg", "servico_id": "20", "pergunta": "x", "resposta": RECUSA, "responde": False})
    negativos = [{"id": "10-0-dif", "servico_da_pergunta": "10", "pergunta": "Como peço o serviço 10?",
                  "fichas": ["20", "30", "40"]},
                 {"id": "20-0-dif", "servico_da_pergunta": "20", "pergunta": "y", "fichas": ["10", "30", "40"]}]
    exemplos = montar(pares, {"20-0"}, negativos, _trechos(), n_corrigir=5, n_recusar=5)
    pares_usados = {e["par"] for e in exemplos}
    assert "20-0" not in pares_usados and "10-9-neg" not in pares_usados
    assert [e["id"] for e in exemplos if e["tipo"] == "recusar"] == ["10-0-dif-rev"]
    corrigir = [e for e in exemplos if e["tipo"] != "recusar"]
    assert 1 <= len(corrigir) <= 5  # os sorteados com só o número trocado saem (sem_numero)
    assert all(p["veredito"] != "contradita" for e in corrigir for p in e["problemas"])


def test_treino_monta_a_revisao_igual_ao_pipeline():
    e = {"id": "10-0-rev", "par": "10-0", "tipo": "remover", "servico_id": "10", "pergunta": "Como peço o benefício?",
         "rascunho": "Peça pelo Meu INSS. Leve RG.", "resposta": "Peça pelo Meu INSS.", "responde": True,
         "problemas": [{"afirmacao": "Leve RG.", "veredito": "nao_encontrada",
                        "resposta_verificacao": "não consta nos trechos"}]}
    [ex] = montar_exemplos([e], _trechos())
    sistema, usuario = ex["prompt"][0]["content"], ex["prompt"][1]["content"]
    assert REVISAO in sistema
    assert usuario.endswith(entrada_revisao(e["pergunta"], [], e["rascunho"], e["problemas"]).split(
        "Pergunta do cidadão:")[1])
    assert '"resposta": "Peça pelo Meu INSS."' in ex["completion"][0]["content"]


def test_ruido_da_revisao_segue_o_par():
    par = {"id": "10-0", "pergunta": "Como peço o benefício do INSS?"}
    revisao = {"id": "10-0-rev", "pergunta": par["pergunta"]}
    recusa = {"id": "10-0-dif-rev", "pergunta": par["pergunta"]}
    com, _ = com_ruido([par, revisao, recusa], fracao=1.0)
    assert com[0]["pergunta"] == com[1]["pergunta"] == com[2]["pergunta"] != par["pergunta"]


def test_amostra_estratificada_e_reprovados_saem_do_treino(tmp_path):
    import csv

    from cidadaogpt.ajuste.exemplos_revisao import COLUNA_REVISAO, reprovados_na_revisao, sortear_amostra

    exemplos = [{"id": f"{g}-{i}", "primeiro": g} for g in ("inserir", "numero", "remover") for i in range(10)]
    exemplos += [{"id": f"recusar-{i}"} for i in range(10)]
    amostra = sortear_amostra(exemplos, 20)
    contagem = {g: sum(e["id"].startswith(g) for e in amostra) for g in ("inserir", "numero", "remover", "recusar")}
    assert contagem == {"inserir": 5, "numero": 5, "remover": 5, "recusar": 5}
    validada = tmp_path / "validada.csv"
    with validada.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", COLUNA_REVISAO])
        w.writerows([["inserir-0", "s"], ["numero-1", "N"], ["remover-2", ""]])
    assert reprovados_na_revisao(validada) == {"numero-1"}


def test_tipo_numero_sai_depois_do_sorteio():
    from cidadaogpt.ajuste.exemplos_revisao import sem_numero

    original, trocada = "O prazo é de 30 dias.", "O prazo é de 60 dias."
    numero = {"afirmacao": trocada, "veredito": "contradita", "resposta_verificacao": original}
    base = {"id": "1-0-rev", "tipo": "numero", "primeiro": "numero", "rascunho": "Peça no Meu INSS. " + trocada,
            "problemas": [numero], "resposta": "Peça no Meu INSS. " + original}
    assert sem_numero(base) is None
    inserida = {"afirmacao": "Frase de outro serviço.", "veredito": "nao_encontrada", "resposta_verificacao": "não consta"}
    duplo = {**base, "tipo": "inserir+numero", "rascunho": base["rascunho"] + " Frase de outro serviço.",
             "problemas": [numero, inserida]}
    limpo = sem_numero(duplo)
    assert limpo["rascunho"] == "Peça no Meu INSS. " + original + " Frase de outro serviço."
    assert limpo["problemas"] == [inserida] and limpo["tipo"] == "inserir" and limpo["primeiro"] == "inserir"
    recusa = {"tipo": "recusar", "problemas": [numero]}
    assert sem_numero(recusa) is recusa
