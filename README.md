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

As hipóteses (H1 a H4), as métricas e a análise estatística estão na proposta, em [`docs/`](docs/).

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

O código cobre a coleta do corpus e a busca lexical (BM25) do protótipo. A busca densa e a híbrida, o assistente e as condições C1 a C4 entram nas próximas fases.

## Como rodar

Requer Python 3.11 ou superior. Rode os comandos de dentro da pasta `cidadaogpt-seguro/`:

```bash
cd cidadaogpt-seguro
pip install -r requirements.txt

# 1. Baixa os serviços pela API do gov.br e grava data/corpus/servicos_<data>.json
python -m cidadaogpt.coleta

# 2. Mostra quantos trechos o corpus gera e um exemplo
python -m cidadaogpt.trechos

# 3. Mede a busca (Recall@1, Recall@5, MRR) nas perguntas do protótipo
python -m cidadaogpt.avaliar_busca
```

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `cidadaogpt-seguro/cidadaogpt/coleta.py` | Download pela API `servicos.gov.br/api/v1/servicos/orgao/{siorg}`, filtro por cidadãos, raspagem da data de "Última Modificação" |
| `cidadaogpt-seguro/cidadaogpt/trechos.py` | Um trecho de visão geral e um por etapa de cada serviço |
| `cidadaogpt-seguro/cidadaogpt/busca.py` | BM25 com radicalização por prefixo; ranking por serviço |
| `cidadaogpt-seguro/cidadaogpt/avaliar_busca.py` | Métricas de recuperação por estrato linguístico |
| `cidadaogpt-seguro/data/corpus/` | Snapshots datados do corpus |
| `cidadaogpt-seguro/eval/perguntas_prototipo.jsonl` | 24 perguntas de teste com o serviço esperado |
| `docs/` | Proposta do projeto (vale a versão mais recente) |
| `Artigos/` | PDFs das referências citadas na proposta |

## Fonte dos dados

- API de Serviços do Portal gov.br, documentada no [Catálogo Conecta](https://www.gov.br/conecta/catalogo/apis/api-de-servicos).
- Códigos SIORG da [API do SIORG](https://estruturaorganizacional.dados.gov.br/doc/estrutura-organizacional/resumida?codigoPoder=1&codigoEsfera=1).

O conteúdo é o mesmo da Carta de Serviços em PDF que o gov.br gera para cada órgão. Os órgãos atualizam as fichas continuamente, por isso os experimentos usam um snapshot congelado: `servicos_2026-11-15.json`.

**Atenção:** `trechos.py` e `avaliar_busca.py` carregam sempre o snapshot **mais recente** de `cidadaogpt-seguro/data/corpus/`. Se você rodar a coleta de novo, ela grava um `servicos_<data de hoje>.json` nessa pasta, e todas as avaliações passam a usar esse arquivo sem aviso. Para coletar sem trocar o corpus dos experimentos, grave o resultado fora dessa pasta:

```bash
python -m cidadaogpt.coleta --saida <outro caminho>.json
```

## Licença

Ainda a definir, antes da entrega de 08/01/2027. A proposta prevê licença aberta para o repositório e para o conjunto de teste.
