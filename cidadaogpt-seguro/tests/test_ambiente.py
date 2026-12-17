"""O ambiente do Python, sem carregar modelo nenhum: os outros testes usam um LLM falso e o BM25 e não importam
as bibliotecas da busca por embedding nem as do modelo local."""


def test_bibliotecas_da_busca_e_do_modelo_local_carregam():
    """A busca usa o sentence-transformers; a C4-base e a C4, o transformers em 4 bits.
    Em 17/12/2026, no notebook, o pacote `kernels` deixado pelo transformers 5.27 quebrava a importação do 5.12
    do experimento ("Either a revision or a version must be specified"), sem nenhum outro teste falhar."""
    import sentence_transformers  # noqa: F401
    from transformers import AutoModelForCausalLM, BitsAndBytesConfig  # noqa: F401
