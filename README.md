# CidadãoGPT-Seguro

Assistente RAG que orienta o cidadão sobre serviços públicos federais a partir das Cartas de Serviços do gov.br. Ele acha o serviço, responde com as informações relevantes e cita a página oficial. Quando a base não dá suporte à resposta, ele se abstém e encaminha ao atendimento humano.

Projeto da disciplina Inteligência Artificial Generativa — Mestrado em IA, IDP.

## Recorte

Proteção social, 203 serviços voltados a cidadãos:

| Órgão | SIORG | Serviços |
|---|---|---|
| INSS | 1934 | 104 |
| Ministério do Trabalho e Emprego | 308820 | 67 |
| MDS | 308796 | 31 |
| Caixa | 91 | 1 |

## Como rodar

Requer Python 3.11 ou superior.

```bash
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
| `cidadaogpt/coleta.py` | Download pela API `servicos.gov.br/api/v1/servicos/orgao/{siorg}`, filtro por cidadãos, raspagem da data de "Última Modificação" |
| `cidadaogpt/trechos.py` | Um trecho de visão geral e um por etapa de cada serviço |
| `cidadaogpt/busca.py` | BM25 com radicalização por prefixo; ranking por serviço |
| `cidadaogpt/avaliar_busca.py` | Métricas de recuperação por estrato linguístico |
| `data/corpus/` | Snapshots datados do corpus |
| `eval/perguntas_prototipo.jsonl` | 24 perguntas de teste com o serviço esperado |

## Fonte dos dados

- API de Serviços do Portal gov.br, documentada no [Catálogo Conecta](https://www.gov.br/conecta/catalogo/apis/api-de-servicos).
- Códigos SIORG da [API do SIORG](https://estruturaorganizacional.dados.gov.br/doc/estrutura-organizacional/resumida?codigoPoder=1&codigoEsfera=1).

O conteúdo é o mesmo da Carta de Serviços em PDF que o gov.br gera para cada órgão. O snapshot em `data/corpus/` congela o corpus usado nos experimentos, já que os órgãos atualizam as fichas continuamente.
