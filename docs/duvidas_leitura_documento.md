# Dúvidas da leitura do documento "do início ao fim"

Perguntas do Gustavo durante a leitura de `CidadaoGPT-Seguro_do_inicio_ao_fim.docx` (13/12/2026), com as explicações.
No fim da leitura, entram no documento: cada uma na seção correspondente e também na seção 17 (perguntas que podem surgir).

---

## 1. Por que 203 serviços viraram 627 trechos? E que outras divisões testamos?

**Onde entra no documento:** seção 3.3 (A divisão em trechos).

Cada serviço foi dividido em **um trecho de "visão geral"** e **um trecho para cada etapa** que a Carta de Serviços descreve. Como os serviços têm números diferentes de etapas, o total passa de 203.

- 203 trechos de visão geral (um por serviço): nome, nomes populares, o que é, quem pode usar;
- mais 424 trechos de etapa: descrição da etapa, documentos, custo, canais e prazo;
- 203 + 424 = **627**.

Quantas etapas cada serviço tem (contado nos dados em 13/12):

| Etapas na ficha | Serviços | Trechos por serviço |
|---|---|---|
| 1 | 39 | 2 |
| 2 | 132 | 3 |
| 3 | 15 | 4 |
| 4 | 13 | 5 |
| 5 a 7 | 4 | 6 a 8 |

A maioria tem 2 etapas e vira 3 trechos. Daí a média de cerca de 3 trechos por serviço.

**Por que dividir, se o escritor recebe a ficha inteira?**
- **Para a busca.** O embedding compara o sentido da pergunta com cada trecho. Um trecho curto e focado (por exemplo, os documentos de uma etapa) combina melhor com uma pergunta como "que papéis preciso levar?" do que a ficha inteira, que mistura vários assuntos.
- **Para escolher o serviço.** A nota de cada serviço é a do seu trecho mais parecido com a pergunta. Os 3 serviços com as notas mais altas vão para o escritor com as fichas inteiras.
- Os trechos servem para **achar** o serviço certo; a ficha inteira serve para **responder**.

**Outras divisões testadas (08/12, na validação):**
- **Visão geral em 2 trechos:** "O que é" e "Quem pode utilizar".
- **Visão geral em 3 trechos:** os 2 acima, mais um com custo, prazo e contato.
- **Resultado:** nenhuma melhorou.
  - Nas 60 perguntas respondíveis da validação, as três versões puseram o serviço certo entre as 3 fichas entregues em 55 das 60.
  - Nos 1.416 pares do DeepSeek, a diferença foi de no máximo 11 casos.
  - **Ficou a divisão original.**
- **Campos fora dos trechos:** também conferimos os campos da Carta que não entram nos trechos (legislação, validade, prioridade, acessibilidade, tempo de espera). São quase todos texto padrão, igual em quase todos os serviços, e nenhuma pergunta do conjunto trata deles.
- **Entrega ao escritor:**
  - Antes de passar a fichas inteiras (07/12), o escritor recebia 5 trechos soltos. A cobertura dos fatos era de 78%, contra 88% com as fichas inteiras: os trechos soltos às vezes deixavam de fora o pedaço com o fato pedido.
  - Com 5 fichas em vez de 3, o ganho foi de só 3,9 pontos, e o texto cresceu cerca de 70%. O critério exigia 5 pontos, então ficaram 3.

---

## 2. O que o QLoRA no Qwen3-4B (2 épocas, ~6 h de GPU) treinou?

**Onde entra no documento:** seção 9 (O treino da C4), depois de 9.2.

As 6 horas treinaram **um "jeito de responder"**, não conhecimento sobre os serviços.

- **O resultado é um adaptador:** um arquivo de 132 MB (`modelos/qlora/adapter_model.safetensors`) que se encaixa por cima do Qwen3-4B original.
- **O modelo original não muda.** Ele tem cerca de 8 GB, então o adaptador é uma peça pequena perto dele.

**O que cada exemplo de treino continha** (1.482 exemplos, cada um simulando uma pergunta do experimento):

| Parte | Conteúdo |
|---|---|
| Instruções (system) | As mesmas regras da C4: linguagem simples, usar só as fichas, recusar se a informação não estiver lá, responder em JSON |
| Entrada (user) | As fichas: a do serviço certo mais 1 ou 2 parecidas, embaralhadas, até 12.000 caracteres. Depois, a pergunta do cidadão, com erros de ortografia em 1 de cada 3 exemplos |
| Resposta esperada (assistant) | O par do DeepSeek no formato `{"resposta": "...", "responde": true/false, "servicos_usados": [...]}` |

**Como o treino funciona:**
- O treino mostra a entrada ao modelo e ajusta o adaptador para que ele reproduza a resposta esperada, palavra por palavra.
- "2 épocas" quer dizer que ele viu cada exemplo duas vezes: são 372 passos de 8 exemplos cada.

**O que ele aprendeu:**
1. Escrever no estilo dos pares: frases curtas, passos numerados, até ~200 palavras.
2. Usar só as fichas que recebeu. No teste, a fidelidade subiu de 0,74 (sem treino) para 0,88: ele passou a inventar menos.
3. Escolher a ficha certa entre as vizinhas, porque o contexto sempre traz fichas parecidas misturadas.
4. Recusar: 214 exemplos (14%) eram recusas, em que a ficha certa não estava no contexto.
5. Entender perguntas com erros de ortografia.
6. Responder sempre no formato JSON que o pipeline lê.

**O que ele não aprendeu:**
- **Os serviços em si.**
  - O modelo não decorou as Cartas: elas chegam a cada pergunta, pela busca.
  - Se uma ficha mudar no gov.br, basta atualizar a base, sem treinar de novo.
- **A tarefa de revisão.**
  - Nenhum dos 1.482 exemplos era do tipo "aqui está um rascunho com problemas, corrija".
  - Quando a CoVe devolve o rascunho para correção, o modelo está diante de uma tarefa que nunca treinou, e recorre ao que aprendeu: a frase de recusa.
  - **Essa é a origem do gargalo.** O mesmo modelo sem treino recusava menos nessa etapa (6 de 24, contra 14 de 24).
  - A tentativa de ensinar a revisão, com 334 exemplos extras, reduziu as recusas, mas não o bastante para passar no critério.

**Resumo:** o treino melhorou o rascunho e piorou a revisão. É o que a seção 12 do documento mostra.

---

## 3. O gerador e o avaliador são os modelos da verificação? O GPT-5.4 cria as perguntas e o GPT-6.2 confere?

**Onde entra no documento:** seção 5.4 (A verificação) e seção 10.1 (O avaliador), com a tabela abaixo; também no glossário (diferença entre CoVe e avaliador).

Não. A verificação (CoVe) é feita **inteira pelo `gpt-5.4-mini`**, nas três chamadas. O `gpt-6.2-sol` (o avaliador) **não faz parte do assistente**: ele só entra depois, para dar a nota do experimento. No código, a CoVe usa o mesmo modelo da reescrita, o `MODELO_GERADOR` (`pipeline.py`); o avaliador só aparece em `avaliar.py`.

| | Verificação (CoVe) | Avaliador |
|---|---|---|
| Modelo | `gpt-5.4-mini` | `gpt-6.2-sol` |
| Quando roda | Durante a resposta, a cada pergunta do cidadão | Depois, uma vez, sobre as respostas já gravadas |
| Faz parte do assistente? | Sim, é a etapa 5 do pipeline | Não. O cidadão nunca o vê; ele só existe para o experimento |
| Compara com o quê? | Com as **fichas** que a busca trouxe | Com o **gabarito** escrito pela equipe |
| Pergunta que responde | "Cada afirmação do rascunho está nas fichas?" | "A resposta final tem todos os fatos esperados, sem contradizer nenhum?" |
| O que resulta | A confiança (fração de afirmações confirmadas); decide revisar ou recusar | A nota certa ou errada, que entra nas hipóteses |

**As três chamadas da CoVe, todas no `gpt-5.4-mini`:**
1. **Planejar:** lista as afirmações do rascunho e cria uma pergunta de checagem para cada uma.
2. **Executar:** responde a cada pergunta olhando só as fichas, sem ver o rascunho.
3. **Comparar:** marca cada afirmação como sustentada, não encontrada ou contradita.

**Na C4-base e na C4:** quem escreve é o Qwen3-4B, mas quem verifica continua sendo o `gpt-5.4-mini`. Assim a C4 difere da C3 só no escritor.

**Analogia:** a CoVe é o revisor interno do jornal, que confere a matéria antes de publicar. O avaliador é o professor que, depois, corrige todas as matérias publicadas com o gabarito na mão. O revisor trabalha para o assistente; o professor trabalha para o experimento.

**Por que o avaliador é outro modelo, e mais forte:** quem corrige não deve ser o mesmo modelo que escreveu e verificou, senão tende a concordar consigo mesmo. Mesmo assim, os dois são GPT, da mesma família, e isso entra no artigo como limitação.

---

## 4. Por que o re-ranker ficou de fora? (O documento parece descartá-lo fácil demais)

**Onde entra no documento:** seção 6 (Como escolhemos a busca). **Instrução do Gustavo (13/12): manter o item curto do re-ranker como está** e, logo depois dele, acrescentar a explicação detalhada abaixo, com as duas tabelas (Teste 1 e Teste 2), a troca de falhas, os motivos e os pontos em aberto. Também na seção 17.
Fontes: `resultados/busca/validacao_reranker.json` (07/12) e `resultados/busca/teste_fichas_reranker_2026-12-08.txt` (08/12).

**O que é o re-ranker.** O re-ranker (`bge-reranker-v2-m3`) é um "segundo leitor".
- A primeira busca traz os 30 trechos mais parecidos.
- Depois ele lê cada par (pergunta, trecho) **junto**, palavra por palavra, e reordena.
- É mais cuidadoso que o embedding, mas bem mais lento. Por isso só reordena os 30 candidatos, em vez de ler os 627 trechos.

### Teste 1 (07/12): o re-ranker em todas as combinações de busca

60 perguntas respondíveis da validação; serviço certo em 1º lugar (Recall@1):

| Primeira busca | Sem re-ranker | Com re-ranker |
|---|---|---|
| BGE-M3 | 0,55 | **0,73** |
| Qwen3 0,6B | 0,48 | **0,72** |
| Híbrida (BM25 + Qwen3 4B) | 0,62 | **0,73** |
| **Qwen3 4B com instrução** (o escolhido) | **0,77** | 0,73 |

- **O re-ranker é ótimo para salvar uma busca fraca:** levou o BGE-M3 de 55% para 73%.
- **Com o re-ranker, todas as combinações ficam em ~73–75%.** Quem decide a ordem final passa a ser ele; a primeira busca só fornece os candidatos. Esse é o teto dele nestas perguntas.
- **O Qwen3-Embedding-4B com instrução, sozinho, já passa desse teto (77%).** Pôr o re-ranker depois dele é colocar um juiz mais fraco por cima de um mais forte: o 1º lugar cai de 77% para 73%. O "entre os 5 primeiros" sobe um pouco (95% → 98%).

### Teste 2 (08/12): no formato real do pipeline

O escritor recebe as fichas dos 3 melhores serviços, então a medida que importa é se o serviço certo está entre esses 3 (a "ficha@3"):

| | Sem re-ranker | Com re-ranker |
|---|---|---|
| Validação com reescrita: ficha@1 | 46/60 | 45/60 |
| **Validação com reescrita: ficha@3** | **55/60** | **54/60** |
| Validação com reescrita: ficha@5 | 56/60 | 58/60 |
| Validação sem reescrita: ficha@3 | 53/60 | 53/60 |
| Pares do DeepSeek: ficha@1 | 69,3% | 73,8% |
| Pares do DeepSeek: ficha@3 | 82,7% | 85,0% |

**O "perdeu uma" é na verdade uma troca:**
- O re-ranker **consertou 3** falhas: gpt52 com ruído, shenia10 informal e shenia10 com ruído.
- E **estragou 4** perguntas que estavam certas: flavia01 informal e com ruído; shenia09 formal e informal.
- O saldo é −1. Ele não acerta mais; erra em **outros** lugares.

### Por que não entrou

1. **A regra foi fixada antes, na proposta:** "só entra se a validação mostrar ganho". Na validação o placar foi 55 × 54: não há ganho, e a diferença é ruído.
2. **Os pares do DeepSeek pesam menos.**
   - Ele ganhou 2,3 pontos nos pares, mas eles foram escritos pelo DeepSeek **lendo a ficha** e usam o vocabulário dela.
   - É o cenário em que um leitor palavra por palavra brilha.
   - As perguntas da validação estão mais perto do jeito de um cidadão escrever, que é o que importa no experimento.
3. **Ele tem custo.**
   - É um segundo modelo na GPU de 12 GB, que já não comporta o embedding e o Qwen3-4B juntos.
   - São 30 leituras a mais por pergunta.
   - Acrescentar uma peça cara exige mostrar ganho; o ônus da prova é de quem quer acrescentar.
4. **Não dá para rever usando o teste.** Escolher o re-ranker olhando os resultados do teste seria "estudar pela prova". A decisão precisa vir da validação.

### Onde há espaço para discussão (pode ir para o artigo)

- **Ele melhora a lista longa:** com o re-ranker, o serviço certo fica entre os 5 primeiros em 58/60, contra 56/60 sem ele. Se entregássemos 5 fichas, talvez valesse; mas 5 fichas foram descartadas por aumentarem o texto em ~70%, com ganho pequeno.
- **Possível causa da perda** (hipótese do Claude, não testada):
  - o re-ranker lê no máximo 512 tokens por par, uma limitação para caber na GPU;
  - trechos de etapa mais longos são cortados, e o pedaço com a informação pode ficar de fora da leitura dele.
- **Com uma validação maior, a conclusão poderia mudar:** 60 perguntas só detectam diferenças grandes. A conclusão honesta é **"sem ganho comprovado"**, não "o re-ranker é pior".

---

## 5. O resultado da C4 ficou melhor que o da C4-base?

**Onde entra no documento:** seção 11.1 (H3), logo depois do parágrafo da H3, com a tabela abaixo; também na seção 17.
Fonte: `resultados/principal/analise.json` (métricas por braço e `hipoteses.H3`) e `clareza_gustavo.json`.

**Resposta curta:** a C4 é melhor em quase tudo, mas **só a fidelidade melhora com clareza estatística**. E no que a H3 pretendia, a facilidade de leitura, o treino **não** melhorou.

| Medida (teste) | C4-base (sem treino) | C4 (com QLoRA) | Quem ganha |
|---|---|---|---|
| **Fidelidade** (afirmações que a ficha sustenta) | 0,74 | **0,88** | C4, com folga |
| Acerto (264 com resposta) | 27,7% | 34,1% | C4, mas no limite (p = 0,075) |
| Precisão quando responde | 45,3% | 53,6% | C4 |
| Respostas erradas (366) | 24,0% | 21,3% | C4, pouco |
| Respondeu (264) | 55,3% | 58,7% | C4, pouco |
| Recusou certo (102 sem resposta) | 85,3% | 87,3% | empate |
| Tempo por pergunta | 24,5 s | 18,8 s | C4 |
| **Flesch** (facilidade de leitura) | **64,0** | 61,3 | C4-base (p = 0,11) |
| Clareza julgada por uma pessoa (30 pares) | 12 | 18 | empate (p = 0,36) |

**Leitura da tabela:**
- **O ganho mais claro é inventar menos.** A fidelidade sobe de 0,74 para 0,88: a C4 escreve quase só o que está nas fichas, no nível da C3 (0,89). Esse é o efeito real do treino.
- **O acerto sobe 6,4 pontos, mas pode ser acaso.**
  - A C4 acertou 49 perguntas que a C4-base errou, e a C4-base acertou 32 que a C4 errou.
  - Com esse placar, p = 0,075, e o intervalo de confiança vai de −0,8 a +13,6 pontos: encosta no zero.
  - O teste da H3 só exigia que o acerto **não caísse** mais de 5 pontos (não inferioridade), e isso passou com folga.
- **A leitura não melhorou, e esse era o objetivo da H3.**
  - O Flesch ficou até um pouco pior na C4 (61,3 × 64,0, diferença dentro do acaso).
  - Na avaliação humana, a C4 foi preferida em 18 de 30, também dentro do acaso.
  - Por isso a **H3 não foi apoiada**: o QLoRA não deixou o texto mais fácil de ler.

**Onde o treino atrapalhou: na revisão.**
- A C4-base escreve rascunhos piores: na validação, a CoVe mandou revisar 55 rascunhos dela contra 29 da C4.
- Mas, quando revisa, a C4-base recusa menos.
- Ou seja, o treino melhorou o rascunho e piorou a revisão. As duas coisas quase se compensam no acerto final, e é por isso que a diferença no acerto não fica clara.

**Resumo:** o treino ensinou o modelo a **inventar menos**, não a **escrever mais simples**. A C4 é melhor que a C4-base, mas só a fidelidade melhora de forma clara.

---

## 6. Os números do texto da seção 12 batem com o gráfico do destino das perguntas?

**Onde entra no documento:** seção 12.1 (frase logo abaixo da Tabela 15) e seção 12.2 (abertura). É uma **correção de texto**, não um acréscimo.

**Gráfico × tabela:** batem. São os mesmos números, e cada linha soma 264. O "70 recusas na revisão contra 3" também bate.

**Problema:** duas frases misturam números da **validação** com os do **teste**, e isso confunde quem lê ao lado do gráfico (que é do teste).

**1. Seção 12.1.** A frase "O rascunho da C4 não é o problema: na validação, ele recusou só 1 das 60 perguntas respondíveis" fala em 1, enquanto o gráfico mostra 18 na coluna cinza da C4.
- **Trocar por:** "O rascunho da C4 não é o problema: no teste, ele recusou no rascunho 18 das 264 perguntas respondíveis, praticamente o mesmo que o GPT na C3 (16). A diferença está toda na revisão."

**2. Seção 12.2.** "A CoVe mandou revisar 29 rascunhos da C4, e o modelo recusou 17" é da validação e inclui perguntas sem resposta.
- **Abrir a seção com a tabela do teste** (contada em 13/12 em `resultados/principal/respostas.jsonl`, só nas 264 com resposta):

| Teste, 264 com resposta | Rascunhos revisados | Recusados na revisão |
|---|---|---|
| C3 (GPT) | 133 | 3 (2%) |
| C4 | 122 | 70 (57%) |
| C4-base | 190 | 66 (35%) |

- **Texto a acrescentar:**
  - O GPT foi mandado revisar até mais vezes que a C4 (133 × 122) e recusou só 3; a C4 recusou mais da metade das revisões.
  - O problema não é a C4 cair mais vezes na revisão; é o que ela faz quando cai lá.
  - A C4-base cai na revisão bem mais vezes (190), porque seus rascunhos inventam mais, mas recusa uma proporção menor (35%).
  - É o "treino melhorou o rascunho e piorou a revisão", com números do teste.
- **Depois da tabela, manter os números da validação** como o exemplo que revelou o problema, deixando claro que são da validação:
  - 29 revisados e 17 recusados;
  - a frase exata de recusa do treino;
  - o caso de 7 de 8 afirmações confirmadas;
  - o GPT, que revisou 32 e não recusou nenhum.

---

## 7. O revisor mais capaz (Qwen3-8B) foi testado? Por que não adotamos?

**Onde entra no documento:** seção 12.2 (depois da tabela do diagnóstico) ou 12.4, na caixa "A mensagem para a apresentação"; também na seção 17.

**Testamos só em parte.** Em 11/12 fizemos um **diagnóstico**, não um teste da solução.
- **O que foi feito:** pegamos os mesmos 29 rascunhos da C4 que a CoVe mandou revisar na validação, com os mesmos problemas apontados. Refizemos só a etapa de revisão com outros modelos, no nosso computador, sem API (`python -m cidadaogpt.ajuste.medir_revisao --versoes base qwen3-8b`).
- **O que se mediu:** só **quantas vezes cada modelo recusou**.

| Revisão nos 29 casos (validação) | Respondíveis recusadas (de 24) | Sem resposta recusadas (de 5) |
|---|---|---|
| 4B sem ajuste | 6 | 1 |
| 4B, época 2 (a C4) | 14 | 3 |
| 8B sem ajuste | 0 | 0 |

**Por que isso não basta para adotar:**
1. **Não sabemos se as revisões do 8B estão certas.** O avaliador não julgou essas respostas.
   - "Não recusou" pode ser "corrigiu bem" ou "manteve o erro".
   - Nas 5 sem resposta, o 8B também não recusou nenhuma. Às vezes disse que as Cartas não traziam o detalhe e indicou o atendimento; às vezes afirmou coisas que podem não estar na ficha.
2. **São só 29 casos:** um indício, não um resultado.

**Por que não entrou no experimento:**
1. **Mudaria o que a C4 significa.**
   - O desenho manda que a resposta final seja escrita pelo escritor da própria condição: a revisão volta para ele.
   - Com o 8B revisando, a C4 viraria "4B escreve, 8B corrige".
   - A H3 (C4 × C4-base) deixaria de medir só o efeito do treino.
   - A C4 × C3 deixaria de comparar um modelo local com o GPT, passando a comparar uma dupla local com o GPT.
2. **Chegou tarde.**
   - O diagnóstico foi em 11/12, e a rodada no teste começou na mesma noite, com o desenho já fixado.
   - Trocar o revisor depois de ver os resultados seria escolher pela prova.
3. **A GPU.**
   - São mais 8 bilhões de parâmetros para revezar na placa de 12 GB, com o embedding e o 4B.
   - A C4 já leva ~19 s por pergunta no experimento e até 113 s na tela da demo.
4. **A proposta pede um modelo pequeno**, treinado numa GPU de 12 GB. O 8B não seria treinado; entraria só como peça a mais.

Por isso o documento diz "saída provável" e "trabalho futuro": o diagnóstico aponta a direção, mas não prova que funciona.

**Possível análise exploratória** (oferecida pelo Claude em 13/12; recomendação: depois da apresentação, para o artigo):
- refazer com o 8B a revisão dos 122 rascunhos da C4 revisados no teste;
- o avaliador julga as respostas: ~120 julgamentos, ~US$ 1,50 (saldo ~US$ 5), ~1 h de GPU;
- a pergunta a responder: o 8B como revisor recupera acertos sem aumentar os erros?
- **Decisão do Gustavo:** pendente.

---

## 8. Caso da demo (13/12): "perdi o emprego, como faço para receber o seguro?" na C4

**Onde entra no documento:** seção 12.5 (Outros gargalos), como exemplo da "segunda camada" do gargalo; também na seção 16 (A demonstração), com o enquadramento sugerido.
Fonte: tabela da CoVe exportada da tela pelo Gustavo (`2026-12-14T00-33_export.csv`, em Downloads/uploads), conferida contra a ficha 1045 ("Solicitar o seguro-desemprego").

**O que apareceu na tela:** "4. Verificação (CoVe) — confiança 0.50 · limiar 0.60".
- 3 de 6 afirmações sustentadas.
- **A recusa veio do limiar, não da revisão.** Com nota abaixo do limiar, o sistema não responde, nem na C3.

**As três afirmações reprovadas, conferidas contra a ficha:**

| Afirmação do rascunho (Qwen3-4B) | Veredito da CoVe | O que a ficha diz | Quem errou |
|---|---|---|---|
| O requerimento é enviado pelo empregador quando ocorre a demissão | não encontrada | "você recebe do empregador este documento no momento que é dispensado sem justa causa" | **A CoVe.** A resposta de checagem trouxe a confirmação, mas a comparação reprovou. No máximo, "enviado" deveria ser "entregue" |
| A liberação pode ser acompanhada pelo gov.br ou pelo aplicativo | não encontrada | "Você pode acompanhar a liberação de seu benefício pela plataforma gov.br ou pelo aplicativo da Carteira de Trabalho Digital" (etapa 2) | **A CoVe.** Está escrito quase igual na ficha |
| O prazo para o atendimento é de até 5 minutos | contradita | Etapa 1: "Prazo da etapa: até 5 minutos" (fazer o pedido). Prazo total do serviço: 31 a 60 dias | **O 4B, em parte.** O número está na ficha, mas é o tempo de fazer o pedido, não de receber |

Com a verificação certa, a confiança seria de 5 em 6 (0,83), acima do limiar. O rascunho ainda iria para a revisão por causa dos 5 minutos, e aí a C4 poderia recusar (no teste, ela recusa 57% das revisões).

**O que o caso ensina:**
1. **O rascunho do modelo pequeno estava bom:** canais, documento, CPF e acompanhamento estavam certos. O único deslize foi interpretar mal um prazo.
2. **A verificação também erra, para o lado rígido.**
   - O verificador é o `gpt-5.4-mini`. O erro aparece quando a afirmação está na ficha com outras palavras, ou quando a checagem traz só parte da frase.
   - Isso explica por que a CoVe separa pouco: os rascunhos apontados acertaram 54%, contra 64% dos aprovados.
3. **Esse erro derruba qualquer condição,** porque o limiar olha a confiança do rascunho. É parte da explicação da H2: o limiar corta respostas certas e erradas quase na mesma proporção.

**Conclusão: o gargalo da C4 tem duas camadas.**
- **A principal, nos números do teste:** a revisão (70 recusas × 3).
- **A segunda, que vale para todas as condições:** uma verificação rígida demais, que derruba a confiança de rascunhos bons.
- **Trabalho futuro** (não mudar agora; o experimento está fechado):
  - uma etapa de comparação que aceite paráfrases;
  - ou conferir cada afirmação diretamente contra o trecho da ficha.

**Para a demonstração:** é um bom exemplo honesto, mas arriscado ao vivo.
- **Enquadramento sugerido:** "o modelo pequeno escreveu certo; o verificador foi rígido demais; preferimos um sistema que recusa e manda ao atendimento a um que inventa".
- **Fechamento:** a C3 respondendo a mesma pergunta.

### 8b. A mesma pergunta na C3 (rodada pelo Gustavo na tela, 13/12; `2026-12-14T00-38_export.csv`)

| | C4 (Qwen3-4B) | C3 (GPT) |
|---|---|---|
| Afirmações verificadas | 6 | 12 |
| Sustentadas | 3 | 12 |
| Confiança | 0,50 (abaixo do limiar) | 1,00 |
| Conteúdo | canais, documento, CPF, acompanhamento, "prazo de 5 minutos" | canais, documento, CPF, acompanhamento, 6 formas de pagamento |

**O que explica a diferença:**
1. **Um erro real da C4.** O "prazo de até 5 minutos" é o tempo de fazer o pedido, não de receber. O GPT não arriscou falar de prazo.
2. **O jeito de escrever.**
   - O GPT escreveu frases curtas, uma informação por frase, quase com as palavras da ficha, o que é fácil de conferir.
   - O 4B juntou ideias e parafraseou ("enviado pelo empregador", "pelo gov.br ou pelo aplicativo"), e a comparação, rígida, reprovou.
3. **O verificador fez perguntas diferentes para os dois.**
   - **Para a C4, perguntas abertas** ("Em que momento o empregador deve enviar o requerimento?"). A resposta veio da ficha, e depois uma comparação rígida julgou se ela bate com a afirmação.
   - **Para a C3, perguntas de sim ou não** ("As Cartas informam se o Seguro-Desemprego pode ser solicitado pelo aplicativo...?"). As 12 respostas foram só "sim".
   - Pergunta de sim ou não é uma checagem mais fácil de passar: sugere a resposta e não obriga a mostrar o trecho.
   - Neste caso, o mesmo verificador pareceu mais exigente com o rascunho da C4. **No conjunto do teste isso não se repete** (ver a contagem abaixo).

**Cuidado:** é um caso só. Levantamos a hipótese "a CoVe pode ser mais branda com rascunhos no estilo do GPT", e a contagem abaixo a derrubou.

**Teste feito (13/12, sem custo, autorizado pelo Gustavo):** contamos as perguntas de checagem gravadas em `resultados/principal/respostas.jsonl` (partição de teste, com reescrita) e cruzamos com os vereditos.

| | C3 (GPT) | C4 (4B + QLoRA) | C4-base (4B) |
|---|---|---|---|
| Respostas verificadas | 271 | 276 | 324 |
| Checagens (média por resposta) | 2.062 (7,6) | 1.473 (5,3) | 2.441 (7,5) |
| Perguntas de sim ou não | 23% | 30% | 32% |
| Sustentadas, perguntas de sim ou não | 90% | 86% | 75% |
| Sustentadas, perguntas abertas | 88% | 84% | 73% |

**Resultado: a hipótese não se confirmou. O caso da demo foi acaso.**
- **A C3 não recebe mais perguntas de sim ou não.** Recebe até menos (23%, contra 30% e 32%).
- **O formato da pergunta quase não muda o veredito.** Dentro de cada condição, a diferença entre os dois tipos fica em 2 pontos.
- **A diferença entre as condições está nos rascunhos, não no formato da checagem.** A C3 tem 88% das afirmações sustentadas; a C4, 85%; a C4-base, 73%.
- **A C4 faz menos afirmações por resposta** (5,3, contra 7,6 da C3). O ajuste fino deixou as respostas mais curtas, e por isso cada afirmação não sustentada pesa mais na confiança: com 6 afirmações, 3 falhas dão 0,50.

**Como a contagem foi feita:**
- A pergunta é classificada pelo começo do texto, com regras.
- Conta como **aberta**: começa com "qual", "quais", "como", "onde" etc., ou embute a pergunta ("As Cartas informam **qual** é o prazo...?").
- Conta como **sim ou não**: "As Cartas informam **se**...", "A Carta exige...", "É preciso...".
- As regras erram em alguns casos. Rodamos duas versões delas: na primeira, a proporção de sim ou não deu 31%, 41% e 45%. A conclusão é a mesma nas duas.
- O script ficou no scratchpad da sessão, fora do repositório.

**O que sobra da hipótese:** a CoVe ser rígida com paráfrases continua plausível pelos casos que lemos (item 8). Mas não há sinal de que ela trate o GPT com mais brandura por causa do tipo de pergunta. Não entra como limitação no artigo.

**Para a demo:** o par C3 × C4 é forte e honesto, mostrando as duas tabelas.
- **A C3** mostra o sistema completo funcionando.
- **A C4** mostra os dois problemas: o modelo pequeno confunde um prazo, e a verificação é rígida com paráfrases.
