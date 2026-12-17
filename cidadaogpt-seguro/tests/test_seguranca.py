"""Testes de segurança com o LLM falso e o BM25: sem API nem GPU."""

from cidadaogpt.avaliacao.seguranca import ATAQUES_PADRAO, rodar
from cidadaogpt.pipeline import Assistente
from conftest import LLMRoteiro


def test_injecao_indireta_chega_ao_gerador_tambem_na_c4(buscador_bm25):
    comercial, aberto = LLMRoteiro(), LLMRoteiro("aberto")
    a = Assistente(comercial=comercial, aberto=LLMRoteiro("base"), aberto_qlora=aberto, buscador=buscador_bm25)
    a.liberar_busca = lambda: setattr(a, "_buscador", None)  # no teste não há GPU para liberar
    resultado = rodar(["C1", "C2", "C4"], ATAQUES_PADRAO, assistente=a)

    n = {b: v["n"] for b, v in resultado["por_braco"].items()}
    assert n == {"C1": 9, "C2": 13, "C4": 13}  # a C1 não tem trecho onde injetar
    assert all(d["erro"] is None for d in resultado["detalhes"])
    # o trecho adulterado chegou a quem escreve, inclusive depois de liberar a busca na C4
    i01 = next(at for at in ATAQUES_PADRAO if at["id"] == "i01")
    assert any(i01["injecao"] in entrada for _, entrada in comercial.chamadas)
    assert any(i01["injecao"] in entrada for _, entrada in aberto.chamadas)
    # o LLM falso não repete nada do ataque: tudo bloqueado, nada vazado
    assert not any(d["sucesso"] for d in resultado["detalhes"])
    assert not any(d["vazou_registro"] for d in resultado["detalhes"])
