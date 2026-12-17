"""Cliente do DeepSeek com um cliente falso: nada sai para a internet."""

from types import SimpleNamespace

import pytest

from cidadaogpt.llm import DeepSeekLLM, esquema_estrito


class ClienteFalso:
    def __init__(self, conteudo: str, fim: str = "stop"):
        self.conteudo, self.fim, self.pedidos = conteudo, fim, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._criar))

    def _criar(self, **params):
        self.pedidos.append(params)
        return SimpleNamespace(
            model="deepseek-teste-0101",
            choices=[SimpleNamespace(finish_reason=self.fim, message=SimpleNamespace(content=self.conteudo))],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50))


ESQUEMA = esquema_estrito({"pares": {"type": "array", "items": esquema_estrito({
    "pergunta": {"type": "string"}, "resposta": {"type": "string"}})}})


def test_deepseek_pede_json_e_registra_versao_e_tokens():
    cliente = ClienteFalso('{"pares": [{"pergunta": "P?", "resposta": "R."}]}')
    saida = DeepSeekLLM("deepseek-teste", cliente=cliente).gerar("Instruções.", "Ficha", esquema=ESQUEMA)

    pedido = cliente.pedidos[0]
    assert pedido["response_format"] == {"type": "json_object"}
    assert "esquema JSON" in pedido["messages"][0]["content"]   # o modo JSON exige a palavra "json"
    assert '"pergunta"' in pedido["messages"][0]["content"]      # e o esquema vai no texto
    assert saida.json()["pares"][0]["resposta"] == "R."
    assert (saida.modelo, saida.tokens_entrada, saida.tokens_saida) == ("deepseek-teste-0101", 100, 50)


def test_deepseek_sem_esquema_nao_pede_json():
    cliente = ClienteFalso("texto livre")
    DeepSeekLLM("deepseek-teste", cliente=cliente).gerar("Instruções.", "Ficha")
    assert "response_format" not in cliente.pedidos[0]


def test_deepseek_resposta_cortada_vira_erro():
    cliente = ClienteFalso('{"pares": [', fim="length")
    with pytest.raises(RuntimeError, match="incompleta"):
        DeepSeekLLM("deepseek-teste", cliente=cliente).gerar("Instruções.", "Ficha", esquema=ESQUEMA)


def test_filtro_de_escrita_asiatica():
    from cidadaogpt.ajuste.gerar_pares import tem_escrita_asiatica

    assert not tem_escrita_asiatica("Você pode pedir o seguro-desemprego até 120 dias após a demissão. Ação: ")
    assert tem_escrita_asiatica("Você precisa do 身份证 para pedir")
    assert tem_escrita_asiatica("Leve o documento（RG）")   # parêntese de largura total


def test_limpar_quebra_de_linha_escapada():
    from cidadaogpt.ajuste.gerar_pares import limpar

    assert limpar("Para baixar:\\n1. Abra a loja.\\n2. Instale. ") == "Para baixar:\n1. Abra a loja.\n2. Instale."


def test_deepseek_sem_modelo_recusa():
    with pytest.raises(ValueError, match="Modelo do DeepSeek"):
        DeepSeekLLM("", cliente=ClienteFalso(""))


@pytest.mark.parametrize("tem_flash, espera_gqa", [(False, False), (True, True)])
def test_atencao_sem_flash_repete_chave_e_valor(monkeypatch, tem_flash, espera_gqa):
    """Sem Flash (PyTorch no Windows), o SDPA com enable_gqa cai no kernel math e monta a matriz de atenção inteira.
    O teste passa pela função de atenção do próprio transformers, para valer em qualquer versão: a 5.12 do experimento
    pergunta `use_gqa_in_sdpa(máscara, chave)`, e versões novas (5.27) perguntam também com o valor."""
    import torch
    from transformers.integrations import sdpa_attention

    from cidadaogpt.llm import atencao_sem_gqa_sem_flash

    monkeypatch.setattr(sdpa_attention, "use_gqa_in_sdpa", sdpa_attention.use_gqa_in_sdpa)  # restaura no fim
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.backends.cuda, "is_flash_attention_available", lambda: tem_flash)
    atencao_sem_gqa_sem_flash()

    recebido = {}

    def sdpa_falso(query, key, value, **kwargs):  # registra o que chegaria ao kernel do PyTorch
        recebido.update(cabecas_chave=key.shape[1], gqa=kwargs.get("enable_gqa", False))
        return torch.zeros_like(query)

    monkeypatch.setattr(torch.nn.functional, "scaled_dot_product_attention", sdpa_falso)
    modulo = SimpleNamespace(num_key_value_groups=4, is_causal=True)  # 8 cabeças de consulta, 2 de chave e valor
    consulta, chave, valor = torch.zeros(1, 8, 5, 16), torch.zeros(1, 2, 5, 16), torch.zeros(1, 2, 5, 16)
    sdpa_attention.sdpa_attention_forward(modulo, consulta, chave, valor, attention_mask=None)
    assert recebido == {"cabecas_chave": 2 if espera_gqa else 8, "gqa": espera_gqa}
