from cidadaogpt.trechos import gerar_trechos, servico_para_trechos

SERVICO = {
    "id": "https://servicos.gov.br/api/v1/servicos/999",
    "nome": "Solicitar Aposentadoria por Idade Urbana",
    "orgao": {"nomeOrgao": "INSS"},
    "palavrasChave": {"item": [{"item": "aposentadoria "}, {"item": "velhice"}, {"item": "Aposentadoria"},
                               {"item": " "}]},
    "etapas": [{"titulo": "Pedir"}],
}


def test_palavras_chave_desligadas_por_padrao():
    """Sem a opção, os trechos ficam como no índice original (mesma assinatura dos embeddings)."""
    assert all("Palavras-chave" not in t["texto"] for t in servico_para_trechos(SERVICO))


def test_palavras_chave_entram_so_na_visao_geral_sem_repeticao():
    geral, etapa = servico_para_trechos(SERVICO, palavras_chave=True)
    assert "Palavras-chave: aposentadoria; velhice" in geral["texto"].splitlines()
    assert "Palavras-chave" not in etapa["texto"]


def test_palavras_chave_nao_mudam_quantos_trechos(trechos):
    from cidadaogpt import config
    from cidadaogpt.trechos import carregar_servicos

    com = gerar_trechos(carregar_servicos(config.snapshot()), palavras_chave=True)
    assert [t["trecho_id"] for t in com] == [t["trecho_id"] for t in trechos]


def test_ficha_inteira_junta_visao_geral_e_etapas(trechos):
    from cidadaogpt.trechos import fichas

    sid = trechos[0]["servico_id"]
    do_servico = [t for t in trechos if t["servico_id"] == sid]
    (ficha,) = fichas([sid], trechos)
    assert ficha["servico_id"] == sid and ficha["url"] == do_servico[0]["url"]
    assert ficha["texto"].count("Serviço:") == 1
    for t in do_servico:                                      # todo o conteúdo de cada trecho está na ficha
        assert t["texto"].partition("\n")[2] in ficha["texto"]
    assert fichas(["nao-existe", sid], trechos)[0]["servico_id"] == sid
