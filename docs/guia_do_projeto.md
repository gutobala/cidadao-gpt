# Guia do CidadãoGPT-Seguro

*Para retomar o projeto sem precisar saber programar. Situação em 03/12/2026.*

## 1. O projeto em poucas palavras

Estamos construindo um assistente que responde dúvidas de cidadãos sobre serviços federais de proteção social: aposentadorias, BPC, seguro-desemprego, Cadastro Único, FGTS etc.

Ele responde só com base nas **Cartas de Serviços do gov.br**, que são as fichas oficiais de cada serviço. Cada resposta cita o link da ficha e a data em que ela foi atualizada. Quando a ficha não traz a resposta, o assistente **prefere não responder** e indica o atendimento humano.

O trabalho não é só construir o assistente. É um **experimento**: medimos se cada peça que acrescentamos realmente melhora as respostas.

**Pergunta de pesquisa (proposta v3).** O assistente com busca nas fichas, com a capacidade de não responder e com um modelo treinado para linguagem simples acerta mais, é mais seguro e mais fácil de ler do que um chatbot comum? E funciona igualmente bem para quem escreve de modo formal, informal ou com erros de ortografia?

**Equipe:** Aliendres, Flávia, Gustavo e Shenia.

**Entregas:**

| Data | Entrega |
|---|---|
| 19/12/2026 | Apresentação com demonstração ao vivo |
| 08/01/2027 | Artigo científico (modelo IDP) e repositório público no GitHub |

## 2. Glossário (os termos que aparecem no resto do guia)

| Termo | O que é, em palavras simples |
|---|---|
| **LLM** | "Modelo de linguagem grande": um programa que escreve texto, como o ChatGPT. |
| **LLM comercial** | Um LLM de uma empresa, usado pela internet e pago por uso. No nosso caso, o GPT da OpenAI. |
| **Modelo aberto** | Um LLM gratuito, que baixamos e rodamos no nosso próprio computador (na placa de vídeo, a GPU). |
| **Token** | Pedaço de palavra. As empresas cobram por milhão de tokens lidos (entrada) e escritos (saída). |
| **Trecho** | Um pedaço de uma ficha de serviço. Cada serviço virou um trecho de "visão geral" e um trecho por etapa; ao todo são 627 trechos. |
| **RAG** | "Geração aumentada por busca": antes de responder, o sistema procura os trechos certos e entrega ao LLM, que responde só com base neles. |
| **BM25** | Busca por palavras iguais, como um buscador clássico. |
| **Embedding** | Um modelo que transforma um texto numa lista de números que representa o seu sentido. Assim, "fui mandado embora" fica perto de "seguro-desemprego", mesmo sem palavras em comum. |
| **Busca híbrida** | Junta o resultado do BM25 com o do embedding. |
| **Re-ranker** | Um segundo modelo que relê os melhores trechos encontrados e reordena por relevância. |
| **Reescrita da pergunta** | O LLM transforma "como fasso pra me aposenta" em uma pergunta clara, antes da busca. |
| **CoVe** (verificação em cadeia) | Depois de escrever a resposta, o sistema cria perguntas de checagem sobre cada afirmação e confere cada uma nos trechos. Sai daí uma nota de confiança. |
| **Abstenção** e **limiar** | Se a confiança fica abaixo de um valor mínimo (o limiar), o assistente não responde e encaminha ao atendimento. |
| **QLoRA** | Uma técnica barata de treinar um modelo aberto num computador comum. Aqui, serve para ensiná-lo a responder em linguagem simples. |
| **Avaliador (LLM juiz)** | Outro LLM que corrige as respostas comparando com o gabarito. Ele mesmo é conferido contra correções feitas por pessoas. |
| **κ de Cohen** | Mede o quanto dois corretores concordam, descontando a concordância por acaso. 1 = concordância total. |
| **Flesch** | Índice de facilidade de leitura, adaptado ao português. Quanto maior, mais fácil. |
| **Validação e teste** | As perguntas são divididas em duas partes. Cerca de 20% (validação) servem para ajustar o sistema; o restante (teste) só é usado no fim, para medir. Assim não "decoramos a prova". |

## 3. Os dados

| Dado | Tamanho | Para que serve | Situação |
|---|---|---|---|
| Fichas do INSS (104), MTE (67), MDS (31) e Caixa (1) | 203 serviços, 627 trechos | A base que o assistente consulta | Pronto. Cópia congelada em 15/11/2026 |
| Fichas de Receita, Polícia Federal, MEC e Saúde | 415 serviços | "Distratores": testam se a busca se confunde com serviços de fora | Pronto |
| Perguntas com gabarito | 100 a 150 perguntas-base × 3 versões | Medir tudo | **Falta fazer** (equipe) |
| Pares pergunta-resposta para treino | 1.000 a 2.000 | Treinar o modelo aberto da C4 | Falta gerar |

**As três versões de cada pergunta** (os "estratos"):

| Estrato | Exemplo |
|---|---|
| Formal | "Como solicito a certidão de tempo de contribuição?" |
| Informal | "queria saber como faz pra pegar aquele papel do tempo que trabalhei" |
| Com ruído | "como solisito certidao tenpo de contribuiçao" |

**Como as perguntas são produzidas:**
- **Pela equipe, às cegas:** cada integrante escreve 12 perguntas sem olhar o catálogo, como um cidadão faria: 8 que uma ficha responde, 2 sobre um serviço da base pedindo um detalhe que a ficha não traz e 2 de fora do escopo. São ~48 ao todo. Elas são o controle: mostram se o assistente funciona com o jeito real de escrever, e não só com as palavras das fichas.
- **Por LLM:** um LLM gera o restante a partir das fichas, ~80 com resposta e ~15 de fora do escopo, e a equipe revisa. Total: ~143 perguntas-base. No artigo, os resultados saem também separados por origem (equipe × LLM).
- **Ruído:** a versão com erros de ortografia é gerada automaticamente, por regras.
- **Sem resposta:** cerca de 20% das perguntas não têm resposta na base (por exemplo, IPTU ou saque-aniversário do FGTS). Elas medem se o assistente sabe recusar.
- **Gabarito:** cada pergunta traz a ficha que a responde e a "resposta esperada": os itens que uma boa resposta precisa conter (documentos, prazo, custo, canal, requisito). A seção 3b explica.
- **Revisão:** a equipe revisa tudo e mede o κ entre dois revisores numa amostra de ~50 perguntas.

## 3b. Como preencher a planilha de perguntas

Cada integrante preenche uma cópia de `cidadaogpt-seguro/eval/modelo_perguntas.xlsx`. A planilha tem três abas:
- **Instruções:** o passo a passo abaixo.
- **Perguntas:** uma linha por pergunta. A linha cinza "Ex." no topo é um exemplo e não é importada.
- **Serviços:** as 203 fichas do escopo, com órgão, nomes populares e link, para procurar com Ctrl+F.

**O que o assistente sabe (o escopo).** Ele só conhece as fichas de 4 órgãos federais:

| Órgão | Fichas | Temas principais |
|---|---|---|
| INSS | 104 | aposentadorias, BPC/LOAS, auxílio por incapacidade (antigo auxílio-doença), pensão por morte, salário-maternidade, auxílio-reclusão, certidão de tempo de contribuição, extrato do CNIS, empréstimo consignado, revisão e recurso, seguro-defeso |
| Ministério do Trabalho e Emprego | 67 | seguro-desemprego, abono salarial (PIS), Carteira de Trabalho Digital, vagas no Sine, denúncia trabalhista, eSocial do empregador doméstico |
| MDS | 31 | Cadastro Único, Bolsa Família, Vale Gás, CRAS e CREAS, Carteira da Pessoa Idosa |
| Caixa | 1 | sacar o FGTS |

Ele **não sabe**, e deve recusar: impostos e CPF (Receita Federal), passaporte (Polícia Federal), SUS e remédios, Enem e Fies, carteira de identidade, CNH, IPTU e outros assuntos de estados e prefeituras.

A equipe precisa conhecer os **temas**, mas não a lista de serviços, porque as perguntas são escritas às cegas.

**Os passos:**
1. **Escrever às cegas.** Pôr o nome na célula amarela e escrever as 12 perguntas **antes** de abrir a aba Serviços ou o gov.br. Cada pergunta tem duas versões na mesma linha, formal e informal, e as duas são a **mesma dúvida**, com a mesma resposta. A versão com erros de ortografia é gerada pelo programa. A divisão:
   - **8 que uma ficha responde:** "fui mandado embora por justa causa por causa de falta, posso pegar o seguro desemprego";
   - **2 recusas difíceis**, sobre um serviço da base, mas pedindo um detalhe que a ficha não traz: "por quantos dias recebo o salário-maternidade?" (a ficha não diz a duração). São as mais valiosas, porque o GPT "sabe" a resposta de memória e a IA geradora não cria esse tipo;
   - **2 recusas fáceis**, de fora do escopo: "tem como parcelar o IPVA atrasado?".

   Dar preferência ao INSS (metade da base) e ao MDS.
2. **Ver se alguma ficha responde.** Só depois do passo 1: procurar a ficha na aba Serviços, abrir o link e ler. A ficha traz a informação pedida?
   - **Sim:** escolher a ficha na lista da coluna "Ficha que responde".
   - **Não:** escolher "Não" e deixar o resto da linha em branco. Vale quando nenhuma ficha trata do assunto, ou quando a ficha existe mas não traz o detalhe pedido.
3. **Escrever a resposta esperada.** É o que um bom atendente diria, dividido em itens curtos, um fato por coluna (de 1 a 5). Cada item é copiado ou resumido da ficha, nunca da memória. Depois, o avaliador confere se a resposta do assistente traz cada item. Anotar só o essencial: como a resposta correta precisa ter **todos** os itens, um item a mais faz o assistente "errar" sem motivo. Nada de links nem de passo a passo de tela; basta "o pedido é feito pelo Meu INSS". **Se travar, deixar em branco:** o Claude preenche a partir da ficha e a pessoa confere.
4. **Entregar** como `perguntas_<nome>.xlsx` a quem está reunindo as planilhas.

**A resposta esperada depende do que foi perguntado.** Com a mesma ficha (seguro-desemprego):

| Pergunta | A ficha responde? | Resposta esperada |
|---|---|---|
| "como eu peço o seguro-desemprego?" | Sim | pode pedir pelo app Carteira de Trabalho Digital · precisa do Requerimento entregue pelo empregador · o pedido é gratuito |
| "quanto tempo demora pra sair?" | Sim | entre 31 e 60 dias corridos |
| "até quando posso pedir?" | **Não**: a ficha não diz o prazo para pedir | (em branco) |

**Marcar "Não" não é erro.** As perguntas marcadas com "Não" são justamente as que medem se o assistente sabe recusar.

**Fichas de outros órgãos não aparecem na lista.** A lista só tem as 203 fichas do escopo. As 415 fichas "distratoras" (Receita, Polícia Federal, MEC e Saúde) não aparecem, e o assistente também não as conhece: elas servem só para um teste da busca. Uma pergunta sobre outro órgão, portanto, não acha ficha e fica com "Não", que é o certo.

**Os erros que podem acontecer e como evitá-los:**
- **Nome parecido.** "Atualizar Dados do Imposto de Renda" é do INSS e serve só para quem recebe benefício. Não responde a "como declaro o imposto de renda?", que é da Receita: a resposta certa é Não.
- **Ficha certa, detalhe ausente.** É o caso do "até quando posso pedir?" acima. É preciso ler a ficha antes de marcar Sim.
- **Versões que pedem coisas diferentes.** "Como solicito a Certidão de Tempo de Contribuição?" (ficha 2551, só para servidor público) e "como saber quanto tempo de contribuição eu tenho?" (ficha 2523, o extrato do CNIS) parecem a mesma dúvida, mas são serviços diferentes. A formal e a informal precisam apontar para a mesma ficha. (Esse par virou duas perguntas separadas, ótimas para testar a busca.)
- **Pegar os erros:** o Claude confere cada planilha contra as fichas antes da importação, sem gastar a API, e a revisão por uma segunda pessoa, já prevista no plano, pega o que escapar.

**Como as planilhas entram no projeto:** quem cuida da Frente 1 junta todas com um comando (está no README). Esse comando gera as versões com ruído, separa validação e teste e aponta problemas, como "Sim" sem ficha escolhida ou pergunta sem resposta esperada.

## 4. Como o assistente responde: as 6 etapas e quem faz cada uma

| # | Etapa | O que acontece | Quem faz | Onde roda |
|---|---|---|---|---|
| 1 | Filtro de dados pessoais | Troca CPF, NIS, telefone, nomes e termos de saúde por marcadores ([CPF], [NOME]…) **antes** de qualquer IA ver a pergunta | Regras fixas e o spaCy (um reconhecedor de nomes, que não é IA generativa) | Nosso computador |
| 2 | Reescrita da pergunta | Deixa a pergunta clara e cria variações para a busca | LLM comercial (GPT) | OpenAI |
| 3 | Busca nas fichas | Acha os 5 trechos mais relevantes | BM25 + embedding (+ re-ranker, se valer a pena) | Nosso computador |
| 4 | Escrita da resposta | Resposta em linguagem simples, usando só os trechos | GPT (C1 a C3) ou modelo aberto (C4) | OpenAI ou nosso computador |
| 5 | Verificação e abstenção | A CoVe confere cada afirmação. Se a confiança é baixa, não responde | GPT confere; o rascunho com problemas volta para quem escreveu, para corrigir | OpenAI |
| 6 | Resposta ao cidadão | Junta a resposta, o link e a data da ficha, o aviso de que é uma IA e o botão "falar com um atendente" | O código, com dados da própria ficha (o link nunca é inventado pelo modelo) | Nosso computador |

Cada atendimento fica registrado com a pergunta já mascarada, os trechos usados, o modelo, a decisão de responder ou não, o custo e o tempo.

## 4b. Onde está o RAG, e por que usamos um LLM comercial

**RAG é uma arquitetura, não um modelo.**
- A **busca** (etapa 3) acha os trechos certos.
- O **LLM** (etapa 4) só redige a resposta a partir deles.

Qualquer LLM pode ser o redator, comercial ou aberto, e continua sendo RAG.

**O RAG é o que nós construímos:**
- a base congelada das 203 fichas;
- a divisão em 627 trechos com link e data;
- a busca BM25, os embeddings, a busca híbrida e o re-ranker (tudo rodando no nosso computador);
- a reescrita da pergunta;
- o prompt que entrega só os trechos e proíbe conhecimento externo;
- a verificação contra os trechos;
- a citação tirada da própria ficha.

O GPT nunca consulta a internet nem o catálogo. Ele só vê os 5 trechos que a nossa busca escolheu.

**Por que o GPT escreve as respostas de C1 a C3:**
1. **Para medir o RAG, o redator precisa ficar fixo.** A H1 compara o mesmo GPT sem busca (C1) e com busca (C2). Só a busca muda, então a melhora vem dela.
2. **A comparação justa é contra um modelo forte.** O GPT já sabe bastante sobre esses serviços. A pergunta interessante é se o RAG ajuda mesmo assim.
3. **Prazo e demonstração.** A C3 faz ~5 chamadas por pergunta. Rodar tudo no modelo aberto da nossa GPU levaria dias, com respostas piores. Por isso a equipe manteve o GPT em 21/11.
4. **A C4 responde à objeção.** Ela troca o GPT por um modelo aberto local, como faria um órgão que não quer mandar perguntas dos cidadãos para fora. A comparação C4 × C3 mostra quanto se perde.

**Risco a vigiar:** o GPT pode ignorar os trechos e responder com o que já sabe. Isso é controlado de três formas:
- o prompt proíbe usar conhecimento externo;
- a métrica de fidelidade confere se cada afirmação está na ficha;
- a C1 mostra o que o GPT sabe sem a busca.

**Onde está o custo:** a busca custa zero, porque roda no nosso computador. O gasto em dólar vem do GPT escrevendo, verificando e avaliando.

## 5. Todos os modelos do projeto

**Coluna "Situação":** "equipe" = decidido na proposta ou pela equipe; "sessão com o Claude" = escolhido nas sessões de trabalho com o Claude; "sugestão do Claude" = **eu propus e a equipe ainda precisa confirmar.**

| Modelo | Tipo | Tarefa | Onde roda | Situação |
|---|---|---|---|---|
| GPT da OpenAI | LLM comercial | Escreve as respostas de C1 a C3; faz a reescrita e a CoVe em todas as condições | OpenAI (pago) | Fornecedor OpenAI: equipe, em 21/11, por ser a única chave disponível |
| ↳ `gpt-5.4-mini-2026-03-17` | modelo exato do GPT gerador | idem | OpenAI | **Sugestão do Claude**, com base no teste de custo (seção 9). Ainda não está configurado |
| ↳ `gpt-6.2-sol` | GPT avaliador | Corrige as respostas: fatos certos e fidelidade à ficha | OpenAI | Avaliador ser outro GPT: sessão com o Claude. Modelo exato: **sugestão do Claude** |
| `Qwen3-4B-Instruct-2507` | modelo aberto, 4 bilhões de parâmetros | Escreve as respostas da C4-base (sem treino) e da C4 (com QLoRA) | Nossa GPU (RTX 3060, 12 GB) | **Sugestão do Claude.** A equipe precisa confirmar; ainda não foi baixado. O código foi testado com uma versão menor (0.6B) |
| BM25 | busca por palavras | Linha de base da busca | Nosso computador | Equipe |
| BGE-M3 | embedding (não usa instrução) | Busca por sentido | Nossa GPU | Candidato da proposta. Está como padrão por enquanto |
| Qwen3-Embedding-0.6B | embedding (usa instrução), pequeno | Busca por sentido | Nossa GPU | Candidato da proposta |
| Qwen3-Embedding-4B | embedding (usa instrução), grande | Busca por sentido; mostra se tamanho importa | Nossa GPU | Candidato da proposta |
| `bge-reranker-v2-m3` | re-ranker | Reordena os trechos | Nossa GPU | Proposta: "só entra se a validação mostrar ganho". Modelo exato: sugestão do Claude |
| spaCy `pt_core_news_sm` | reconhecedor de nomes | Etapa 1, o filtro | Nosso computador | Sugestão do Claude (ferramenta, não muda o experimento) |

**O embedding final** (BGE-M3, Qwen3 0.6B ou Qwen3 4B) é escolhido na comparação de busca (seção 7) e fica fixo de C2 a C4.

## 6. O experimento: 5 condições e 4 hipóteses

Cada condição muda **uma única coisa** em relação à anterior. Assim, a diferença de resultado só pode vir dessa mudança.

| Condição | Busca nas fichas | Verificação e abstenção | Quem escreve a resposta |
|---|---|---|---|
| C1 | Nenhuma: só instruções ao GPT (três variantes: zero-shot, few-shot com exemplos, e "pense passo a passo") | Não | GPT |
| C2 | Reescrita + busca híbrida | Não | GPT |
| C3 | Igual à C2 | CoVe + limiar | GPT |
| C4-base | Igual à C2 | Igual à C3 | Modelo aberto, sem treino |
| C4 | Igual à C2 | Igual à C3 | O mesmo modelo aberto, treinado com QLoRA |

As três variantes da C1 são testadas na validação, e a melhor vai para o teste.

| Hipótese | O que afirma | Comparação | Como decidimos se foi confirmada |
|---|---|---|---|
| H1 | Buscar nas fichas acerta mais que só instruir o GPT | C2 × C1 | Teste de McNemar na taxa de acerto |
| H2 | Verificar e se abster reduz respostas erradas sem deixar de responder demais | C3 × C2 | McNemar nas respostas erradas, e a cobertura não pode cair mais de **10 pontos percentuais** |
| H3 | O treino QLoRA deixa as respostas mais fáceis de ler, sem errar mais | C4 × C4-base | Flesch maior (teste de Wilcoxon), e o acerto não pode cair mais de **5 pontos percentuais** |
| H4 | Quem escreve informal ou com erros recebe respostas piores, e a reescrita diminui essa diferença | Estratos × com e sem reescrita, em C2 e C3 | Compara a diferença entre formal e os outros estratos, com e sem reescrita (intervalo por bootstrap) |
| — | Um modelo aberto, que roda dentro do órgão sem mandar dados para fora, chega perto do GPT? | C4 × C3 | Só descritiva, sem teste |

Os limites de **10 e 5 pontos** e a forma exata do teste da H4 são **sugestões do Claude**. A proposta diz só "sem redução relevante" e "sem perda". A equipe precisa fixar esses valores **antes** de ver os resultados.

**Estatística (proposta):** McNemar e bootstrap com 95% de confiança, e correção de Holm-Bonferroni porque são quatro testes (nível de significância de 5%).

## 7. As comparações da busca

1. **Quem acha melhor o serviço certo?** BM25 × BGE-M3 × Qwen3 0.6B × Qwen3 4B × busca híbrida × híbrida + re-ranker. As medidas:
   - Recall@1: o serviço certo veio em 1º lugar?
   - Recall@5: veio entre os 5 primeiros?
   - MRR: dá nota maior quanto mais alto ele aparece.
2. **Instruções também ajudam a busca?** O Qwen3 foi treinado para receber uma instrução antes da pergunta ("encontre o serviço público que responde a esta pergunta"); o BGE-M3, não. Rodamos os dois com e sem a instrução. O BGE-M3 serve de controle.
3. **A busca se confunde com serviços parecidos de outros órgãos?** Acrescentamos 415 serviços de fora ao índice.

**Resultado preliminar,** com as 24 perguntas de teste do código, escritas pela equipe:

| Buscador | Recall@1 | MRR |
|---|---|---|
| BM25 | 0,67 | 0,77 |
| BGE-M3 sozinho | 0,79 | 0,89 |
| Híbrida (BM25 + BGE-M3) | 0,88 | 0,93 |
| Híbrida + re-ranker | 0,96 | 0,98 |

- Os três embeddings ficaram praticamente empatados.
- A instrução não ajudou em nenhum.
- Com só 24 perguntas, isso é só um indício.

## 8. Como medimos a qualidade

| O que | Como | Hipótese |
|---|---|---|
| Correção | O avaliador confere se a resposta tem todos os fatos do gabarito, sem contradizer nenhum | H1, H3 |
| Busca | Recall@1, Recall@5, MRR | H1, H4 |
| Fidelidade | Fração das afirmações da resposta que a ficha sustenta (método RAGAS) | H1, H2 |
| Abstenção | Curva risco × cobertura: quanto erra × quanto responde, em cada limiar possível | H2 |
| Leitura fácil | Índice de Flesch, e uma avaliação humana de clareza numa amostra | H3 |
| Equidade | Diferença de desempenho entre os 3 estratos | H4 |
| Segurança | Tentativas de enganar o assistente com instruções escondidas ("prompt injection") e de vazar dados pessoais | Exploratória |
| Eficiência | Tempo e custo por atendimento | Descritiva |

**O avaliador também é avaliado.** A equipe corrige à mão ~50 respostas, e calculamos o κ entre essas correções e as do avaliador. Se a concordância for baixa, trocamos o avaliador antes de confiar nos números.

**Definição de "resposta correta":** "todos os fatos do gabarito presentes e nenhum contradito". É uma definição rigorosa e é **sugestão do Claude**; a equipe pode afrouxar, por exemplo, para a maioria dos fatos.

## 9. Custos: o ponto que preocupa

**Teste de custo de 02/12:** 20 perguntas, condições C1 a C3, três candidatos a gerador. Gastou cerca de **US$ 1**.

| Candidato | Aceita "temperatura 0"? (a proposta promete) | Erros vistos | Tempo da C3 | Custo por pergunta (C3) |
|---|---|---|---|---|
| `gpt-6-luna` | Não | Confundiu detalhes; 2 serviços errados em 40 | 15 s | US$ 0,0017 |
| `gpt-5.4-mini` | **Sim** | Nenhum visto | 7 s | US$ 0,0086 |
| `gpt-6.1-terra` | Não | Nenhum visto; explica melhor os termos | 39 s | US$ 0,0172 |

**Estimativa do experimento completo** (~143 perguntas-base × 3 versões ≈ 430, todas as condições, verificação e avaliador; a primeira conta, para ~360 versões, deu ~US$ 80):
- **Sem desconto:** ~US$ 95, ou ~R$ 550. A maior parte é do avaliador.
- **Com os descontos oficiais da OpenAI:** ~US$ 25 a 35 (uns R$ 40 a 50 por pessoa).
  - O "Flex" serve para o gerador e custa metade, com respostas mais lentas.
  - A "API em lote" serve para o avaliador e também custa metade, mas o resultado chega em até 24 h.

Esse caminho foi escolhido numa sessão com o Claude, com teto de US$ 30, mas **a mudança ainda não foi feita no código** (o plano ficou parado).

**Alternativa mais barata** (gerador `gpt-6-luna` e avaliador `gpt-5.4-mini`): ~US$ 6 a 10. Em troca, o gerador é pior e não aceita temperatura 0.

**Tudo com modelos abertos:** custo zero, mas a equipe descartou essa opção em 21/11, por aumentar o risco de não terminar a tempo.

## 10. O que já está pronto e o que falta

**Pronto (código, testado com 44 testes automáticos):**
- coleta das fichas;
- as três formas de busca;
- o assistente nas cinco condições;
- o filtro de dados pessoais;
- a verificação;
- o avaliador;
- a estatística;
- o relatório em HTML;
- a tela de demonstração. A tela tem 4 abas: Assistente, Busca, Resultados e Erros. Abre com `streamlit run app/app.py`, dentro da pasta `cidadaogpt-seguro`.

**Também pronto:**
- a comparação preliminar da busca;
- o teste de custo;
- um ensaio do treino QLoRA com um modelo pequeno, que funcionou;
- a planilha modelo para a equipe escrever as perguntas (seção 3b);
- as 12 perguntas do Gustavo, conferidas contra as fichas (`eval/perguntas_gustavo.xlsx`).

**Falta,** pelo cronograma do plano de trabalho:

| Fase | Datas | O que falta | Quem |
|---|---|---|---|
| 2 | até 04/12 | **Perguntas:** 12 por integrante, às cegas (as do Gustavo estão prontas: `eval/perguntas_gustavo.xlsx`); gerar ~95 por LLM; revisar; κ; separar validação e teste | Todos |
| 2 | até 04/12 | Decidir gerador, avaliador e modelo aberto; conferir os termos de uso da OpenAI para os pares de treino | Equipe |
| 2 | até 04/12 | Comparação de busca com as perguntas reais; fixar o embedding e decidir sobre o re-ranker | Frente 2 |
| 2 | até 04/12 | Gerar e revisar os pares de treino | Frente 4 |
| 3 | 05 a 13/12 | Calibrar o limiar, treinar o QLoRA, validar o avaliador (~50 correções humanas), rodar todas as condições, testes de segurança | Frentes 3 e 4 |
| 4 | 14 a 18/12 | Relatório, números e slides | Todos |
| 5 | 20/12 a 08/01 | Artigo e repositório público | Todos |

**O que trava tudo:** sem as perguntas com gabarito, nada do experimento pode rodar.

**Os responsáveis por frente** estão em branco no plano de trabalho.

## 11. Quem decidiu o quê

| Decisão | Origem |
|---|---|
| Recorte (proteção social, 203 serviços), 5 condições, 4 hipóteses, métricas, estatística | Proposta v3 (equipe) |
| Manter o GPT escrevendo as respostas de C1 a C3, em vez de usar só modelos abertos | Equipe, 21/11 |
| OpenAI como fornecedor | Equipe, 21/11 (única chave) |
| Tela em Streamlit; relatório em HTML; o Claude escreve o código; avaliador = outro GPT | Sessões com o Claude |
| Usar os descontos da OpenAI com teto de US$ 30 | Sessão com o Claude (ainda não implementado) |
| `gpt-5.4-mini` como gerador, `gpt-6.2-sol` como avaliador | **Sugestão do Claude** |
| `Qwen3-4B-Instruct-2507` como modelo aberto | **Sugestão do Claude** |
| Margens de 10 e 5 pontos (H2 e H3), teste da H4, definição rigorosa de "correta", limiar calibrado na C3 e usado também na C4 | **Sugestão do Claude** |
| Detalhes técnicos: 5 trechos por pergunta, forma de juntar BM25 e embedding, o re-ranker `bge-reranker-v2-m3` | **Sugestão do Claude** (ajustáveis na validação) |
| Formato da planilha de perguntas: 25 linhas por pessoa, até 5 itens de resposta esperada, código das perguntas pelo primeiro nome (`flavia01`) | **Sugestão do Claude** |
| 12 perguntas por integrante (8 respondidas + 2 recusas difíceis + 2 recusas fáceis), em vez de ~15; resposta esperada opcional, preenchida pelo Claude e conferida pela pessoa | Gustavo, 03/12 (precisa do aceite da equipe; o plano de trabalho fala em ~15) |
| Geração por LLM reduzida para ~80 + ~15, para o total ficar em ~143 com ~22% de recusas (a proposta pede ~20%) | **Sugestão do Claude** |

## 12. Decisões para levar à equipe

1. **Orçamento.** O caminho com descontos (~US$ 25 a 35) e teto de US$ 30 é aceitável para a equipe, dividido por quatro? Se não, ficar com a alternativa mais barata (~US$ 6 a 10).
2. **Gerador e avaliador.** `gpt-5.4-mini` e `gpt-6.2-sol`, ou outra combinação. Os números do teste estão na seção 9.
3. **Modelo aberto da C4.** `Qwen3-4B-Instruct-2507` ou outro que caiba na GPU de 12 GB.
4. **Termos de uso da OpenAI.** Podemos treinar o modelo aberto com respostas do GPT? Se não, os pares são gerados por um modelo aberto maior.
5. **Critérios das hipóteses,** fixados antes dos resultados:
   - quanto de queda na cobertura é aceitável na H2 (sugestão: 10 pontos);
   - quanto de queda no acerto é aceitável na H3 (sugestão: 5 pontos);
   - o que conta como resposta correta.
6. **Onde escolher o embedding.** O plano de trabalho diz que a comparação de busca roda "no conjunto de teste completo", mas o embedding precisa ser escolhido **antes** do teste. Sugestão: escolher na validação e só relatar a comparação no teste.
7. **Perguntas da equipe.** Aceitar a divisão de 12 por pessoa (8 + 2 + 2) e combinar um prazo realista: a fase 2 do plano fecha em 04/12.
8. **Pendências pequenas:**
   - preencher os responsáveis por frente, inclusive quem recebe e junta as planilhas de perguntas (Frente 1);
   - definir a licença do repositório;
   - decidir se a pasta `Artigos/` (PDFs de terceiros) vai para o repositório público;
   - conferir 5 referências da proposta contra os PDFs: CHEN, ROBERTSON, SU, ZHANG e ZHENG.

## 13. Onde está cada coisa

| Onde | O que tem |
|---|---|
| `docs/` | A proposta (vale a versão mais recente, hoje a v3) e este guia |
| Guia para a equipe (Claude Docs) | Versão deste guia para compartilhar: https://claude.ai/artifact/KAfLKTQUJbycip2QdvJHnv |
| Plano de trabalho (Claude Docs) | Tarefas, fases e cronograma: https://claude.ai/artifact/1hdU3anyF8iWaGHW1ecAkg |
| `README.md` | Como instalar e rodar, comando por comando |
| `cidadaogpt-seguro/eval/modelo_perguntas.xlsx` | A planilha modelo para escrever as perguntas |
| `cidadaogpt-seguro/resultados/` | Tudo o que já rodou: busca, teste de custo, e depois o experimento |
| `Artigos/` | Os PDFs das referências |
