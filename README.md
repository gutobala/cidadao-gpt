# CidadãoGPT-Seguro

Assistente RAG que orienta o cidadão sobre serviços públicos federais a partir das Cartas de Serviços do gov.br. Ele acha o serviço, responde com as informações relevantes e cita a página oficial. Quando a base não dá suporte à resposta, ele se abstém e encaminha ao atendimento humano.

Projeto da disciplina Inteligência Artificial Generativa — Mestrado em Ciência de Dados e Inteligência Artificial, IDP.

## Pergunta de pesquisa

Em que medida um assistente RAG com mecanismo explícito de abstenção e encaminhamento, combinado a um modelo ajustado para linguagem simples, melhora a correção, a segurança e a acessibilidade das respostas em relação ao prompting puro? E esse desempenho se mantém de forma equitativa entre diferentes perfis linguísticos de usuários?

## Experimento

São cinco condições. Cada uma muda um único elemento em relação à anterior:

| Condição | O que muda |
|---|---|
| C1 | LLM comercial, só com prompting (zero-shot e few-shot) |
| C2 | + RAG sobre as Cartas: reescrita da pergunta e busca híbrida (BM25 + embedding) |
| C3 | + verificação da resposta (CoVe) e limiar de abstenção |
| C4-base | Igual à C3, mas a resposta é escrita por um modelo aberto pequeno, sem ajuste |
| C4 | O mesmo modelo aberto, ajustado com QLoRA para linguagem simples |

As perguntas de teste vêm em três estratos linguísticos: formal, informal e com ruído (erros de ortografia, como em "como fasso pra me aposenta por idade").

As hipóteses (H1 a H4), as métricas e a análise estatística estão na proposta, em [`docs/`](docs/). Para uma explicação sem jargão de cada etapa, dos modelos e das decisões pendentes, veja o [guia do projeto](docs/guia_do_projeto.md).

## Entregas

- **19/12/2026:** apresentação com demonstração.
- **08/01/2027:** artigo científico e este repositório público, com código e instruções de reprodução.

## Recorte

Proteção social, 203 serviços voltados a cidadãos:

| Órgão | SIORG | Serviços |
|---|---|---|
| INSS | 1934 | 104 |
| Ministério do Trabalho e Emprego | 308820 | 67 |
| MDS | 308796 | 31 |
| Caixa | 91 | 1 |

## Estado atual

O código cobre o sistema inteiro:
- coleta do corpus;
- busca BM25, densa e híbrida;
- o assistente nas condições C1 a C4;
- avaliação, estatística das hipóteses, relatório e a tela.

Os resultados dependem do que a equipe produz:
- as perguntas com gabarito;
- as anotações humanas;
- a chave da OpenAI.

## Como rodar

Requer Python 3.11 ou superior e, para o modelo aberto (C4) e o ajuste fino, uma GPU NVIDIA. Rode os comandos de dentro da pasta `cidadaogpt-seguro/`.

### Instalação

```bash
cd cidadaogpt-seguro
python -m venv .venv                      # no Windows: .venv\Scripts\activate
pip install -r requirements.txt           # requirements-local.txt para o modelo aberto e o QLoRA
python -m spacy download pt_core_news_sm  # NER do filtro de dados pessoais
cp .env.exemplo .env                      # preencha OPENAI_API_KEY e os modelos
python -m pytest                          # testes (não gastam API nem GPU)
```

Para conferir o custo, preencha `precos.json` com o preço de cada modelo da OpenAI, em US$ por milhão de tokens:

```json
{"<modelo>": {"entrada": 0.0, "saida": 0.0}}
```

### A tela

```bash
streamlit run app/app.py
```

Tem quatro abas:
- **Assistente:** um chat em que se escolhe a condição. Mostra cada etapa: filtro de dados pessoais, reescrita, trechos recuperados, checagens da CoVe, confiança, custo e latência. Também compara condições lado a lado.
- **Busca:** a comparação entre os buscadores.
- **Resultados:** as hipóteses, as métricas e os gráficos, além do botão que gera o relatório.
- **Erros e avaliador:** as respostas erradas lado a lado com o gabarito, e o κ do avaliador.

### Do conjunto de perguntas ao relatório

```bash
# Perguntas: planilhas da equipe -> eval/perguntas.jsonl (gera o ruído, divide validação/teste)
python -m cidadaogpt.dados.perguntas modelo     # eval/modelo_perguntas.xlsx, com instruções e a lista de serviços
python -m cidadaogpt.dados.gerar_perguntas --n 80 --sem-resposta 15     # candidatas por LLM, para revisar
python -m cidadaogpt.dados.perguntas importar eval/perguntas_*.xlsx eval/perguntas_llm.csv
python -m cidadaogpt.dados.perguntas kappa revisao_a.csv revisao_b.csv

# Busca: BM25 x embeddings (com e sem instrução) x híbrida, na validação
python -m cidadaogpt.comparar_busca --perguntas eval/perguntas.jsonl --particao validacao --reranker

# Teste de custo (~20 perguntas) e execução principal
python -m cidadaogpt.experimento --execucao custo --bracos C1 C2 C3 --limite 20 --teste-custo
python -m cidadaogpt.experimento --execucao principal

# Ajuste fino da C4 (conferir os termos de uso antes de gerar os pares com o GPT)
python -m cidadaogpt.ajuste.gerar_pares --por-servico 7
python -m cidadaogpt.ajuste.treinar_qlora

# Avaliação, validação do avaliador, segurança, análise e relatório
python -m cidadaogpt.avaliar --execucao principal
python -m cidadaogpt.avaliar --execucao principal --exportar-amostra 50
python -m cidadaogpt.avaliar --execucao principal --importar-anotacoes amostra_ana.csv --anotador ana
python -m cidadaogpt.avaliacao.seguranca --execucao principal
python -m cidadaogpt.analisar --execucao principal
python -m cidadaogpt.relatorio --execucao principal    # relatorio/principal.html e .md
```

C3, C4-base e C4 rodam no experimento sem limiar e guardam as confianças. A análise então:
1. calibra o limiar de abstenção na validação, pela curva risco-cobertura;
2. escolhe a melhor variante da C1 (zero-shot, few-shot ou CoT);
3. testa H1 a H4 só na partição de teste, com correção de Holm-Bonferroni.

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `cidadaogpt-seguro/cidadaogpt/coleta.py` | Download pela API `servicos.gov.br/api/v1/servicos/orgao/{siorg}`, filtro por cidadãos, raspagem da data de "Última Modificação" |
| `cidadaogpt-seguro/cidadaogpt/trechos.py` | Um trecho de visão geral e um por etapa de cada serviço |
| `cidadaogpt-seguro/cidadaogpt/busca.py` | BM25 com radicalização por prefixo; ranking por serviço |
| `cidadaogpt-seguro/cidadaogpt/densa.py`, `hibrida.py` | Embeddings (BGE-M3, Qwen3-Embedding 0.6B e 4B), fusão RRF e re-ranker opcional |
| `cidadaogpt-seguro/cidadaogpt/comparar_busca.py`, `avaliar_busca.py` | Comparação da recuperação por estrato linguístico |
| `cidadaogpt-seguro/cidadaogpt/filtro.py` | Mascaramento de dados pessoais antes de qualquer chamada ao LLM |
| `cidadaogpt-seguro/cidadaogpt/llm.py` | Adaptadores OpenAI (Responses API) e modelo local em 4 bits |
| `cidadaogpt-seguro/cidadaogpt/reescrita.py`, `geracao.py`, `verificacao.py` | Reescrita da pergunta, prompts (C1 e RAG) e Chain-of-Verification |
| `cidadaogpt-seguro/cidadaogpt/pipeline.py` | O assistente: um só caminho de código para a tela e o experimento |
| `cidadaogpt-seguro/cidadaogpt/experimento.py`, `avaliar.py`, `analisar.py`, `relatorio.py` | Execução, LLM avaliador, análise estatística e relatório |
| `cidadaogpt-seguro/cidadaogpt/avaliacao/` | Avaliador, Flesch, métricas, testes de hipótese e segurança |
| `cidadaogpt-seguro/cidadaogpt/dados/`, `ajuste/` | Conjunto de referência (planilha, ruído, divisão, κ) e QLoRA |
| `cidadaogpt-seguro/app/app.py` | A tela (Streamlit) |
| `cidadaogpt-seguro/data/corpus/` | Snapshots datados do corpus |
| `cidadaogpt-seguro/eval/` | Perguntas (protótipo e conjunto de referência), anotações humanas e ataques |
| `cidadaogpt-seguro/resultados/` | Respostas, avaliações e análises de cada execução (versionadas) |
| `docs/` | Proposta do projeto (vale a versão mais recente) e o guia para quem não é de TI |
| `Artigos/` | PDFs das referências citadas na proposta; ficam só na máquina da equipe, fora do repositório, porque são de terceiros |

## Fonte dos dados

- API de Serviços do Portal gov.br, documentada no [Catálogo Conecta](https://www.gov.br/conecta/catalogo/apis/api-de-servicos).
- Códigos SIORG da [API do SIORG](https://estruturaorganizacional.dados.gov.br/doc/estrutura-organizacional/resumida?codigoPoder=1&codigoEsfera=1).

O conteúdo é o mesmo da Carta de Serviços em PDF que o gov.br gera para cada órgão. Os órgãos atualizam as fichas continuamente, por isso os experimentos usam um snapshot congelado: `servicos_2026-11-15.json`.

**Atenção:** sem configuração, o código carrega sempre o snapshot **mais recente** de `cidadaogpt-seguro/data/corpus/`. Se você rodar a coleta de novo, ela grava um `servicos_<data de hoje>.json` nessa pasta, e todas as avaliações passam a usar esse arquivo sem aviso.

Duas formas de manter o corpus dos experimentos:
- fixar o arquivo no `.env`, com `CIDADAO_SNAPSHOT=servicos_2026-11-15.json`;
- ou gravar a nova coleta fora dessa pasta:

```bash
python -m cidadaogpt.coleta --saida <outro caminho>.json
```

Cada resposta registra o snapshot que usou.

## Licença

Ainda a definir, antes da entrega de 08/01/2027. A proposta prevê licença aberta para o repositório e para o conjunto de teste.
