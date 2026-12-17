# Três perguntas para mostrar a C4

Perguntas em que a C4 respondeu bem na prova (rodada de 11 e 12/12/2026), para usar na apresentação de 19/12 se pedirem para ver o modelo local. Seleção feita pelo Claude em 16/12/2026, a pedido do Gustavo.

**O que é a C4:** o modelo aberto pequeno (Qwen3-4B), ajustado com QLoRA, que roda no nosso computador e escreve a resposta. A reescrita da pergunta e a conferência (CoVe) continuam no GPT.

## Por que estas três

- A C4 acertou as 3 versões da pergunta (formal, informal e com erros de digitação), segundo o avaliador.
- Nas 3 versões, a confiança ficou acima dos limiares da tela (busca ≥ 0,6585; conferência ≥ 0,60). Ou seja, a C4 responderia, em vez de dizer "não sei".
- Nas 3 versões, a conferência confirmou todas as afirmações. A resposta não voltou para revisão, que é onde a C4 costuma travar (o gargalo dos slides 17 e 18).
- A ficha citada é a certa, com link e data.

**Usem a versão informal.** Em nenhuma das três a pessoa diz o nome do serviço: o sistema precisa descobrir sozinho. É também onde o GPT sem as fichas mais erra.

## 1. Cursos de graça do Ministério do Trabalho (gustavo04)

Pergunta da equipe, escrita pelo Gustavo. Órgão: MTE.

- **Pergunta (informal):** "como posso fazer os cursos de graça do ministério do trabalho, para aprender sobre TI"
- **Resposta da C4 na prova:** "Você pode fazer os cursos gratuitos da Escola do Trabalhador 4.0, que é a plataforma do Caminho Digital. Acesse o site https://cadastro.escoladotrabalhador40.com.br/, faça o cadastro e inscreva-se em um ou mais cursos. Os cursos vão desde o básico até avançado, com certificado do Ministério do Trabalho e da Microsoft."
- **Fonte citada:** "Inscrever em curso do Caminho Digital" (https://www.gov.br/pt-br/servicos/inscrever-em-curso-do-caminho-digital), atualizada em 15/12/2025.
- **O que a resposta precisava ter (gabarito):** o cadastro na plataforma de cursos da Escola do Trabalhador 4.0.
- **GPT sem as fichas (C1):** nenhum acerto em 9 tentativas (3 versões × 3 jeitos de instruir o GPT). Mandou procurar o SINE ou "plataformas de qualificação", ou disse que não sabia.
- **Outras condições:** a C3 acertou as 3 versões. Sem o treino (C4-base), o modelo acertou só 1 e recusou as outras 2 na revisão. Aqui o QLoRA fez diferença.
- **No teste (versão informal):** confiança da busca 0,77; 18,6 s no desktop.
- **Outras versões da pergunta:**
  - formal: "Como me inscrever no programa de cursos gratuitos oferecidos pelo ministério do trabalho?"
  - com erros: "como posso fazer os curzos de graça do ministerio do trabaalho pra aprender sobre ti"

## 2. Pensão do Zika junto com o BPC (gpt81)

Pergunta escrita pelo GPT e revisada pela equipe. Órgão: INSS.

- **Pergunta (informal):** "Peguei zika quando estava grávida e meu filho ficou com uma deficiência permanente por causa disso. Ele já recebe a ajuda mensal do governo por ter deficiência. Pode receber também aquela pensão pra quem nasceu com sequelas do zika?"
- **Resposta da C4 na prova:** "Sim, pode. O pedido é feito pela internet, no Meu INSS. Entre com seu CPF e senha, vá em 'Do que você precisa?', digite 'Zika', escolha o benefício e siga as orientações. Você pode receber a pensão junto com a indenização por dano moral, com o BPC LOAS e com benefícios previdenciários de até 1 salário-mínimo."
- **Fonte citada:** "Solicitar Parcela Única e Pensão Especial - Síndrome Congênita do Zika Vírus" (https://www.gov.br/pt-br/servicos/solicitar-parcela-unica-e-pensao-especial-sindrome-congenita-do-zika-virus), atualizada em 19/08/2026.
- **Gabarito:** é permitido receber a pensão especial junto com o BPC.
- **GPT sem as fichas (C1):** ora disse sim, ora disse não. Acertou 3 de 9 tentativas e, em pelo menos 4, disse que não pode. Por exemplo: "Não. Em regra, não é possível acumular o BPC com a pensão especial". Uma mãe que acreditasse deixaria de pedir a pensão.
- **Outras condições:** a C3 acertou as 3 versões; a C4-base, 2 de 3 (recusou a formal na revisão).
- **No teste (versão informal):** confiança da busca 0,84; 18,8 s no desktop.
- **Outras versões da pergunta:**
  - formal: "Durante minha gravidez fui infectada pelo Zika vírus e meu filho nasceu com uma deficiência permanente decorrente da síndrome congênita associada à infecção. Ele já recebe BPC. É possível acumular esse benefício com a pensão especial destinada a esses casos?"
  - com erros: "peguei zika qdo estava grávida e meu filho ficou com uma deficiencia permanente por causa disso ele ja recebe a ajuda mensal do governo por ter deficiencia pode recebe tb aquela pennsao pra quem nasceu com sequelas do zika"

## 3. Documento que comprova a deficiência (gpt83)

Pergunta escrita pelo GPT e revisada pela equipe. Órgão: INSS.

- **Pergunta (informal):** "Tenho deficiência e recebo aquela ajuda de meio salário mínimo porque comecei a trabalhar. Preciso provar que tenho deficiência. Consigo tirar um documento oficial pra isso?"
- **Resposta da C4 na prova:** "Sim, você pode emitir o Certificado da Pessoa com Deficiência. Esse documento serve para comprovar a deficiência. O pedido é feito pela internet, no Meu INSS, sem custo. Você vai precisar de um documento de identificação (RG, CIN, CNH ou CTPS) e do CPF. O documento é gerado de forma automática no momento do pedido."
- **Fonte citada:** "Emitir Certificado da Pessoa com Deficiência" (https://www.gov.br/pt-br/servicos/emitir-certificado-da-pessoa-com-deficiencia), atualizada em 28/08/2026.
- **Gabarito:** quem recebe o auxílio-inclusão pode emitir o certificado, e o certificado serve para comprovar a deficiência.
- **GPT sem as fichas (C1):** na versão formal, que já traz o nome do certificado, acertou 2 de 3. Nas versões em que a pessoa não sabe o nome, errou as 6 tentativas: falou em laudo, em carteiras de estados e cidades, ou disse que "não existe um único documento federal que sirva para tudo".
- **Outras condições:** a C3 acertou 2 de 3 (na formal, o avaliador achou que faltou dizer para que serve o certificado); a C4-base, 2 de 3 (recusou a formal já no rascunho).
- **No teste (versão informal):** confiança da busca 0,75; 18,8 s no desktop.
- **Outras versões da pergunta:**
  - formal: "Recebo auxílio-inclusão em razão da minha deficiência após começar a trabalhar e preciso de um documento oficial que a comprove. Posso emitir o Certificado da Pessoa com Deficiência?"
  - com erros: "tenho deficiencia e recebo aquela ajuda de meio salario mínimo pq comecei a trabalhar preciso prova q tenho deficiência consigo tira um documento oficial pra isso"

## Cuidados

- **São casos escolhidos a dedo.** A C4 acerta as 3 versões em 15 das 122 perguntas-base da prova; a C3, em 31. Essa conta é do Claude e não está na análise oficial. Se mostrarem estas perguntas, digam isso: o número oficial da C4 continua 34% de acerto nas perguntas com resposta, contra 58% da C3.
- **A mais forte para defender é a gustavo04,** que é da equipe. As perguntas escritas pelo GPT se mostraram mais fáceis na prova.
- **Ao vivo, a resposta pode mudar um pouco,** porque a reescrita e a conferência rodam no GPT. Se a conferência apontar algum problema, a C4 pode recusar na revisão. Ensaiem antes: cada pergunta custa centavos de API.
- **Tempo:** no teste, cada pergunta levou de 11 a 19 s no desktop. A primeira pergunta da C4 demora mais, porque carrega o modelo.
- **No notebook,** a C4 só roda se o modelo dela tiver sido copiado (passo A4) e os pacotes dela instalados (final do passo B8). Veja [migrar_para_notebook.md](migrar_para_notebook.md).

## Onde estão os dados

As respostas estão em `cidadaogpt-seguro/resultados/principal/respostas.jsonl`, e as notas do avaliador em `cidadaogpt-seguro/resultados/principal/avaliacoes.jsonl`. Procure, na condição `C4`, pelos identificadores das perguntas: `gustavo04-informal`, `gpt81-informal` e `gpt83-informal`, e as versões terminadas em `-formal` e `-ruido`.
