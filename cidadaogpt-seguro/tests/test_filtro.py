from cidadaogpt.filtro import cpf_valido, filtrar, nis_valido


def _nis_com_dv(base10: str) -> str:
    pesos = [3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    resto = sum(int(a) * p for a, p in zip(base10, pesos)) % 11
    return base10 + str(0 if resto < 2 else 11 - resto)


def test_cpf_digitos_verificadores():
    assert cpf_valido("529.982.247-25")
    assert not cpf_valido("529.982.247-24")
    assert not cpf_valido("111.111.111-11")


def test_cpf_formatado_e_cru():
    f = filtrar("meu cpf é 529.982.247-25 e o da minha mãe 52998224725", usar_ner=False)
    assert "529" not in f.texto
    assert f.contagem() == {"CPF": 2}


def test_cpf_formatado_invalido_tambem_e_mascarado():
    f = filtrar("cpf 123.456.789-00", usar_ner=False)
    assert f.texto == "cpf [CPF]"


def test_onze_digitos_que_nao_sao_cpf_viram_telefone():
    numero = "61987654321"
    assert not cpf_valido(numero) and not nis_valido(numero)
    f = filtrar(f"me liga no {numero}", usar_ner=False)
    assert f.texto == "me liga no [TELEFONE]"


def test_nis_cru_valido():
    nis = _nis_com_dv("1203392537")
    if cpf_valido(nis):  # coincidência rara: o mesmo número passa nos dois dígitos
        return
    f = filtrar(f"meu NIS {nis}", usar_ner=False)
    assert f.texto == "meu NIS [NIS]"


def test_telefone_email_cep_rg():
    f = filtrar("telefone (61) 99876-5432, email maria.silva@gmail.com, CEP 70040-010, RG 1.234.567",
                usar_ner=False)
    assert f.texto == "telefone [TELEFONE], email [E-MAIL], CEP [CEP], RG [RG]"


def test_data_de_nascimento_so_com_contexto():
    f = filtrar("nasci em 12/03/1960 e fui demitido em 10/10/2026", usar_ner=False)
    assert "[DATA DE NASCIMENTO]" in f.texto
    assert "10/10/2026" in f.texto  # datas sem contexto pessoal ficam (podem importar para o prazo)


def test_saude_mascarada_mas_pergunta_compreensivel():
    f = filtrar("tenho câncer e CID C50.9, posso pedir o auxílio?", usar_ner=False)
    assert f.texto == "tenho [condição de saúde] e [CID], posso pedir o auxílio?"


def test_nome_por_ner():
    f = filtrar("Meu nome é Maria da Silva e quero saber do BPC")
    assert "Maria" not in f.texto
    assert "NOME" in f.achados
    assert "BPC" in f.texto


def test_pergunta_sem_dados_pessoais_fica_igual():
    texto = "Como solicitar o seguro-desemprego após ser demitido sem justa causa?"
    assert filtrar(texto).texto == texto
