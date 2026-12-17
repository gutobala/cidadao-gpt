import csv
import json

from cidadaogpt.avaliacao import clareza


def _dados(tmp_path):
    perguntas, respostas = [], []
    for b in range(12):
        for estrato in ("formal", "informal", "ruido"):
            pid = f"b{b:02d}-{estrato}"
            perguntas.append({"id": pid, "base_id": f"b{b:02d}", "estrato": estrato, "pergunta": f"pergunta {pid}",
                              "particao": "teste" if b < 10 else "validacao", "tem_resposta": b != 9})
            for cond in ("C4-base", "C4", "C3"):
                respondeu = not (b == 8 and cond == "C4")  # a C4 recusou a b08: par fica de fora
                respostas.append({"id": f"{pid}-{cond}", "pergunta_id": pid, "condicao": cond,
                                  "respondeu": respondeu, "resposta": f"resposta {cond} {pid}"})
    (tmp_path / "respostas.jsonl").write_text("\n".join(json.dumps(r) for r in respostas), encoding="utf-8")
    return perguntas


def test_planilha_as_cegas_uma_por_base_e_chave_desfaz_o_sorteio(tmp_path):
    perguntas = _dados(tmp_path)
    planilha, chave = clareza.exportar(tmp_path, perguntas, n=30)
    with planilha.open(encoding="utf-8-sig") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    with chave.open(encoding="utf-8-sig") as f:
        k = {l["item"]: l for l in csv.DictReader(f, delimiter=";")}
    # só teste, com resposta, as duas responderam: b00..b07 -> 8 bases, uma versão de cada
    assert len(linhas) == 8
    bases = {k[l["item"]]["pergunta_id"].split("-")[0] for l in linhas}
    assert bases == {f"b{i:02d}" for i in range(8)}
    assert list(linhas[0]) == clareza.CAMPOS  # nenhuma coluna diz a condição nem o registro
    assert all(l["item"].startswith("Q") for l in linhas)
    lados = set()
    for l in linhas:
        c = k[l["item"]]
        assert l["resposta A"].startswith(f"resposta {c['condicao_A']} ")
        assert l["resposta B"].startswith(f"resposta {c['condicao_B']} ")
        assert {c["condicao_A"], c["condicao_B"]} == {"C4", "C4-base"}
        lados.add(c["condicao_A"])
    assert lados == {"C4", "C4-base"}  # a ordem A/B varia

    # o anotador escolhe sempre a C4, menos um empate
    escolhas = {}
    for i, l in enumerate(linhas):
        c = k[l["item"]]
        escolhas[l["item"]] = "empate" if i == 0 else ("A" if c["condicao_A"] == "C4" else "b")
    anotada = tmp_path / "anotada.csv"
    with anotada.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(clareza.CAMPOS)
        for l in linhas:
            w.writerow([l["item"], l["pergunta"], l["resposta A"], l["resposta B"], escolhas[l["item"]], ""])
    r = clareza.resultado(anotada, chave, "teste")
    assert r["contagem"] == {"C4": 7, "C4-base": 0, "empate": 1, "sem_resposta": 0}
    assert r["proporcao_c4"] == 1.0
    assert 0.01 < r["p"] < 0.02  # 7 a 0 no teste do sinal: p = 2 / 2**7
