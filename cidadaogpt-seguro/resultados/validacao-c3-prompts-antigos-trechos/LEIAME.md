# C3 na validação com os prompts antigos

Rodada de comparação de 07/12/2026: a C3 com os prompts do commit 6df7099 (antes da revisão dos prompts) e a entrega de 5 trechos.
Busca, código e modelos são os do commit desta pasta. Só os textos dos prompts mudam.

Como foi rodada (de dentro de `cidadaogpt-seguro/`):

    set CIDADAO_ENTREGA=trechos
    set PYTHONPATH=.
    .venv\Scripts\python.exe resultados\validacao-c3-prompts-antigos-trechos\rodar_prompts_antigos.py --execucao validacao-c3-prompts-antigos-trechos --bracos C3 --particao validacao

As outras rodadas da mesma comparação:
- `validacao-c3-prompts-novos-trechos`: prompts revisados + 5 trechos;
- `validacao-c3-prompts-novos-fichas`: prompts revisados + 3 fichas;
- `validacao-c3-prompts-v2-fichas`: prompts revisados, com a regra de resposta parcial corrigida, + 3 fichas.

O script `resultados/comparar_c3_validacao.py` gera a tabela comparativa.

Em `avaliacoes_regra-estrita.jsonl` estão os vereditos do avaliador com a regra antiga ("fato só em parte = ausente"). Em `avaliacoes.jsonl` estão os da regra atual. Os dois usam o gabarito de antes dos cortes de `eval/cortes_gabarito.csv`.
