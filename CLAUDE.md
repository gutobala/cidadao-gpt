# CidadãoGPT-Seguro

Projeto em equipe (4 pessoas) da disciplina IA Generativa, mestrado do IDP. O que o assistente faz, o recorte dos 203 serviços e como rodar o código estão no [README.md](README.md).

Entregas: apresentação com demo em 19/12/2026; artigo e repositório público em 08/01/2027.

Idioma: português do Brasil em tudo, inclusive perguntas de múltipla escolha e rótulos de opções.

## Fontes da verdade

- **Desenho do experimento:** a versão mais recente da proposta em `docs/` (hoje a `_v3.docx`). A seção abaixo é um resumo dela; se divergirem, vale a proposta.
- **Tarefas, frentes, responsáveis e cronograma:** o plano de trabalho no Claude Docs, https://claude.ai/artifact/1hdU3anyF8iWaGHW1ecAkg. Abra com as ferramentas de docs e releia antes de editar: a equipe também edita, e as edições dela prevalecem.
- **Referências:** os PDFs em `Artigos/`. Confira cada citação da proposta e do artigo contra o PDF correspondente.

## Desenho experimental

| Condição | Escreve a resposta | Busca nas Cartas | Verificação e abstenção |
|---|---|---|---|
| C1 | LLM comercial | nenhuma (só prompting) | nenhuma |
| C2 | LLM comercial | reescrita da pergunta + BM25 + melhor embedding | nenhuma |
| C3 | LLM comercial | igual à C2 | CoVe + limiar de abstenção |
| C4-base | modelo aberto pequeno, sem ajuste | igual à C2 | igual à C3 |
| C4 | o mesmo modelo + QLoRA | igual à C2 | igual à C3 |

- **Etapas auxiliares:** a reescrita da pergunta e a verificação (CoVe) rodam no LLM comercial em todas as condições que têm essas etapas. Assim, C4-base e C4 diferem da C3 só no modelo que escreve a resposta.
- **Hipóteses:**
  - H1 = C2 × C1 (efeito do RAG);
  - H2 = C3 × C2 (verificação e abstenção);
  - H3 = C4 × C4-base (efeito do QLoRA);
  - H4 = diferença entre os estratos (formal, informal, com ruído) × reescrita, em C2 e C3, que também rodam sem reescrita.

  C4 × C3 é só descritiva: mostra se uma alternativa local chega perto do LLM comercial.
- **Busca:**
  - O embedding (BGE-M3, Qwen3-Embedding-0.6B ou 4B) é escolhido antes, na comparação de recuperação, e fica fixo de C2 a C4.
  - O re-ranking por cross-encoder entra só se a validação mostrar ganho.
  - **Na execução, o BM25 ficou de fora** (decisão do Gustavo em 07/12/2026, na validação, antes da rodada no teste): a busca da C2 à C4 é só o Qwen3-Embedding-4B com instrução, sem re-ranker. O gerador recebe as fichas inteiras dos 3 serviços mais bem colocados. Esse e os outros desvios em relação à proposta, com motivo e data, estão na seção 6b de `docs/guia_do_projeto.md`. Não volte a propor a busca híbrida como se fosse o desenho em uso.
- **Conjunto de teste:** 100 a 150 perguntas-base × 3 estratos.
- **Modelo aberto:** pequeno, ajustado com QLoRA numa GPU local de 12 GB.
- **Pares de treino:** 1.000 a 2.000, com revisão humana de uma amostra.
  - Os termos da OpenAI não permitem gerá-los com o GPT (conferido em 04/12/2026: as políticas de uso proíbem preparar, filtrar ou validar dados de treino de modelos que sejam alternativa aos da OpenAI; confirmado pelo suporte da OpenAI, atendente de IA, em 06/12/2026).
  - Por isso os pares saem do DeepSeek pela API (`gerar_pares --deepseek <modelo>`; decisão do Gustavo em 06/12/2026). Os termos da API do DeepSeek permitem usar as saídas para treinar outros modelos (seção 4.2, em vigor desde 29/04/2026). O Qwen3-14B local, plano anterior, não coube na GPU de 12 GB. O modelo exato (o nível Pro) é sugestão do Claude.
  - Antes de gerar, importe as perguntas: o filtro descarta pares parecidos com qualquer pergunta do conjunto de referência, de validação ou de teste.
  - O GPT pode continuar nas perguntas de avaliação e na reescrita e CoVe da C4, porque isso não é treino.
- **Fornecedor (decisão de 21/11/2026):** OpenAI, a única chave que a equipe tem.
  - Gerador `gpt-5.4-mini-2026-03-17` e avaliador `gpt-6.2-sol`: decisão do Gustavo em 07/12/2026, com base no teste de custo. Os dois estão configurados no `.env`.
  - O avaliador é outro GPT, mais forte que o gerador. Ser da mesma família do gerador entra no artigo como limitação.
- **Avaliação:**
  - LLM avaliador validado contra humanos em ~50 respostas (κ de Cohen);
  - estatística: McNemar, bootstrap e Holm-Bonferroni (α = 0,05).
- **Reprodutibilidade:** toda resposta gerada fica salva no repositório, com a versão exata do modelo e a data da execução.

**Por que o LLM comercial escreve as respostas de C1 a C3:**
- O objeto de estudo é o que a equipe constrói em volta do gerador: busca, reescrita, verificação e abstenção. O gerador é só o instrumento.
- Em 21/11/2026 a equipe considerou passar tudo para modelo aberto e manteve este desenho: a troca acrescentava infraestrutura e risco de prazo sem ensinar mais RAG.
- Uma proposta de trocar o gerador vai para a equipe decidir, com o custo em prazo explícito.

## Código (`cidadaogpt-seguro/`)

- **Ambiente:** rode os comandos de dentro de `cidadaogpt-seguro/` com `.venv\Scripts\python.exe`. O venv foi criado com `--system-site-packages` para reaproveitar o torch cu126 global.
- **Testes:** `python -m pytest`. Usam um LLM falso e o BM25, sem gastar API nem GPU. Mantenha a suíte passando a cada mudança.
- **Chamadas pagas:** confirme com o usuário antes de rodar `experimento`, `avaliar`, `gerar_perguntas` ou `gerar_pares` com a chave da OpenAI ou do DeepSeek.
- **Invariantes do desenho:**
  - `pipeline.Assistente.responder` é o único caminho de resposta, usado pela tela, pelo experimento e pelos testes de segurança.
  - O filtro de dados pessoais roda antes de qualquer chamada a um LLM. O `Registro` guarda só o texto mascarado.
  - A resposta final é sempre escrita pelo gerador da condição: a revisão da CoVe volta para ele.
  - O link e a data da fonte saem dos metadados dos trechos, nunca do modelo.
  - No experimento, C3, C4-base e C4 rodam com limiar 0 e guardam as confianças. O limiar é calibrado na validação e aplicado em `avaliacao/metricas.py`; as hipóteses são testadas só na partição de teste.
- **GPU de 12 GB:** carregue um modelo de embedding por vez. O re-ranker usa `max_length=512` e lote 8; sem esses limites, a memória da GPU estoura e o processo trava.

## Documentos da equipe

- **Novas versões:** mudanças num arquivo que a equipe edita entram numa versão nova (`..._v4.docx`, a partir da mais recente). Preserve o idioma pt-BR, os estilos e os ajustes que a equipe fez.
- **Edição de .docx:** altere só o `word/document.xml` (com lxml) e copie as demais partes do pacote byte a byte. Três armadilhas:
  - O `cleanup_namespaces` do lxml apaga prefixos citados em `mc:Ignorable`, e o Word passa a recusar o arquivo. Serialize sem ele.
  - Um parágrafo clonado leva junto o `w14:paraId` e o `w14:textId` do original. Remova os dois do clone.
  - Valide com o `validate.py` da skill docx usando `--original <versão anterior>`. Os erros de `pBdr`/`shd` no `styles.xml` já vêm do modelo original.
- **Conferir o layout sem LibreOffice nem pdftoppm** (é o caso no Windows atual):
  - exporte o PDF pelo Word via COM: `ExportAsFixedFormat(<pdf>, 17)`, em que 17 é o formato PDF;
  - renderize as páginas com `pypdfium2`;
  - no console do Windows, chame `sys.stdout.reconfigure(encoding="utf-8")` antes de imprimir texto com acentos.
