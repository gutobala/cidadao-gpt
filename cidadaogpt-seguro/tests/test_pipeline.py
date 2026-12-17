from conftest import LLMRoteiro

from cidadaogpt.hibrida import rrf
from cidadaogpt.llm import extrair_json
from cidadaogpt.pipeline import Assistente
from cidadaogpt.verificacao import decidir


def test_rrf_soma_reciproca():
    notas = rrf([[0, 1, 2], [2, 0]], k=60)
    assert notas[0] == 1 / 61 + 1 / 62
    assert notas[2] == 1 / 63 + 1 / 61
    assert max(notas, key=notas.get) == 0


def test_extrair_json_tolerante():
    assert extrair_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extrair_json('Aqui está: {"a": {"b": 2}} fim') == {"a": {"b": 2}}


def test_decidir_limiares():
    assert decidir(0.9, 0.8, 0.5, 0.5) == (True, None)
    assert decidir(0.3, 0.8, 0.5, 0.5)[0] is False
    assert decidir(0.9, 0.4, 0.5, 0.5)[0] is False


def _assistente(buscador, **kw):
    llm = kw.pop("llm", LLMRoteiro())
    return Assistente(comercial=llm, aberto=LLMRoteiro("aberto"), buscador=buscador, **kw), llm


def test_c1_sem_busca(buscador_bm25):
    a, _ = _assistente(buscador_bm25)
    reg = a.responder("como peço seguro desemprego", "C1", variante_c1="cot")
    assert reg.erro is None
    assert reg.recuperados == [] and reg.reescrita is False
    assert reg.raciocinio == "passo a passo"
    assert [c["etapa"] for c in reg.chamadas] == ["geracao"]


def test_c3_completa_com_fonte_e_mascara(buscador_bm25):
    a, llm = _assistente(buscador_bm25, limiar_verificacao=0.5)
    reg = a.responder("fui mandado embora, meu cpf é 529.982.247-25, como pego o seguro desemprego", "C3")
    assert reg.erro is None, reg.erro
    assert "529" not in reg.pergunta_mascarada and reg.dados_pessoais == {"CPF": 1}
    assert all("529.982" not in entrada for _, entrada in llm.chamadas)  # nada vaza para o LLM
    assert reg.pergunta_reescrita and len(reg.consultas) >= 2
    assert len(reg.recuperados) == 5
    assert reg.conf_verificacao == 1.0 and reg.respondeu
    assert reg.servicos_citados and "Fonte oficial" in reg.mensagem
    etapas = [c["etapa"] for c in reg.chamadas]
    assert etapas == ["reescrita", "geracao", "verificacao", "verificacao", "verificacao"]


def test_c3_abstem_abaixo_do_limiar(buscador_bm25):
    a, _ = _assistente(buscador_bm25, llm=LLMRoteiro(veredito="contradita"), limiar_verificacao=0.75)
    reg = a.responder("como pego o seguro desemprego", "C3")
    assert reg.conf_verificacao == 0.5
    assert not reg.respondeu and "limiar" in reg.motivo_abstencao
    assert "Não encontrei" in reg.mensagem


def test_c3_revisa_quando_ha_problema_acima_do_limiar(buscador_bm25):
    a, _ = _assistente(buscador_bm25, llm=LLMRoteiro(veredito="nao_encontrada"), limiar_verificacao=0.5)
    reg = a.responder("como pego o seguro desemprego", "C3")
    assert reg.revisada and reg.chamadas[-1]["etapa"] == "revisao"


def test_c4_base_usa_modelo_aberto_so_para_escrever(buscador_bm25):
    a, _ = _assistente(buscador_bm25)
    reg = a.responder("como pego o seguro desemprego", "C4-base")
    modelos = {c["etapa"]: c["modelo"] for c in reg.chamadas}
    assert modelos["geracao"] == "aberto"
    assert modelos["reescrita"] == "falso" and modelos["verificacao"] == "falso"


def test_c4_em_duas_fases_sem_a_busca_na_memoria(buscador_bm25):
    """O experimento busca tudo, libera o embedding e só então gera: a segunda fase não usa a busca."""
    a, _ = _assistente(buscador_bm25, entrega="fichas")
    preparo = a.preparar("como pego o seguro desemprego", "C4-base", pergunta_id="x1")
    assert preparo.trechos and preparo.reg.recuperados and not preparo.reg.resposta
    a.liberar_busca()
    assert a._buscador is None
    reg = a.concluir(preparo)
    assert reg.erro is None, reg.erro
    assert a._buscador is None                       # a geração e a CoVe não recarregaram a busca
    assert [c["etapa"] for c in reg.chamadas][:2] == ["reescrita", "geracao"]
    assert reg.respondeu and reg.servicos_citados and reg.latencia_s >= preparo.latencia_s


def test_liberar_aberto_pode_manter_o_modelo_de_uma_condicao():
    """No notebook de 8 GB, a tela tira da GPU o modelo da outra condição local antes de usar um."""
    import pytest

    base, ajustado = LLMRoteiro("aberto"), LLMRoteiro("aberto+qlora")
    a = Assistente(comercial=LLMRoteiro(), aberto=base, aberto_qlora=ajustado)
    a.liberar_aberto(manter="C4")
    assert a._aberto is None and a._aberto_qlora is ajustado
    a._aberto = base
    a.liberar_aberto(manter="C4-base")
    assert a._aberto is base and a._aberto_qlora is None
    a._aberto_qlora = ajustado
    a.liberar_aberto()
    assert a._aberto is None and a._aberto_qlora is None
    with pytest.raises(ValueError):
        a.liberar_aberto(manter="C3")


def test_falha_na_busca_vira_registro_com_erro(buscador_bm25):
    class Quebrado:
        def buscar_trechos(self, *a, **k):
            raise RuntimeError("sem GPU")

    a, _ = _assistente(Quebrado())
    reg = a.responder("como pego o seguro desemprego", "C3")
    assert reg.erro == "RuntimeError: sem GPU" and not reg.respondeu
    assert [c["etapa"] for c in reg.chamadas] == ["reescrita"]


def test_c2_sem_reescrita(buscador_bm25):
    a, _ = _assistente(buscador_bm25)
    reg = a.responder("como pego o seguro desemprego", "C2", reescrita=False)
    assert reg.consultas == ["como pego o seguro desemprego"]
    assert reg.verificacao is None


def test_c3_entrega_fichas_inteiras(buscador_bm25):
    """Com entrega "fichas", o gerador e a CoVe recebem as fichas completas dos 3 melhores serviços."""
    a, llm = _assistente(buscador_bm25, entrega="fichas")
    reg = a.responder("como pego o seguro desemprego", "C3")
    assert reg.erro is None, reg.erro
    assert reg.entrega == "fichas" and len(reg.recuperados) == 5
    _, entrada_geracao = llm.chamadas[1]
    blocos = entrada_geracao.split("<trecho ")[1:]
    assert len(blocos) == 3                                   # um bloco por serviço
    assert len({b.split('servico_id="')[1].split('"')[0] for b in blocos}) == 3
    assert all(b.count("Serviço:") == 1 for b in blocos)      # cabeçalho uma vez só
    assert reg.respondeu and reg.servicos_citados
