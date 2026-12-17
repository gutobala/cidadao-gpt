# Pedido ao ChatGPT: perguntas novas (lote 2)

Como usar: abra uma conversa nova no ChatGPT, anexe o arquivo `fichas_chatgpt_lote2.md` e cole o texto abaixo da linha. Anote o nome do modelo que aparece no seletor do ChatGPT e a data.

---

Estou montando o conjunto de teste de um assistente que responde dúvidas de cidadãos sobre serviços do governo federal. O assistente só conhece as fichas oficiais de serviço (Carta de Serviços do gov.br). O arquivo anexo traz o texto de 50 fichas, exatamente como o assistente as conhece.

Escreva **uma pergunta-base para cada uma das 50 fichas do anexo**, com a resposta esperada. Todas as perguntas devem ter resposta na ficha correspondente.

## Regras para as perguntas

1. Cada pergunta é uma dúvida real de um cidadão, numa situação concreta (por exemplo: quem pergunta, o que aconteceu, o que quer resolver). Varie os perfis: pessoa idosa, mãe, trabalhador rural, pescador, pessoa com deficiência, empregador doméstico, quem cuida de um parente etc.
2. Escreva duas versões da mesma pergunta:
   - **formal**: português correto, como num formulário de atendimento. Pode usar o nome do serviço.
   - **informal**: como o cidadão escreveria no WhatsApp, com as palavras dele. **Não use o nome oficial do serviço nem siglas que aparecem na ficha**: descreva a situação. Abreviações e linguagem coloquial são bem-vindas, mas não coloque erros de digitação de propósito.
3. As duas versões são a **mesma dúvida, com as mesmas condições**: o que muda é só o jeito de escrever. Nenhuma das duas pode acrescentar ou tirar uma informação que mude a resposta.
4. Uma dúvida por pergunta. Não junte duas perguntas numa só.
5. A resposta tem que estar **no texto da ficha anexada**. Não use o seu conhecimento, a lei ou o site atual do gov.br.
6. Prefira dúvidas cuja resposta esteja nos requisitos, em quem pode pedir, nos documentos, nos prazos, nas condições ou nas exceções da ficha. Evite perguntas cuja resposta seja só "entre no Meu INSS".
7. Não copie frases da ficha na pergunta: o cidadão não conhece o texto da ficha.
8. Não use nomes de pessoas, CPF, endereços nem outros dados pessoais.
9. Assuntos que já têm pergunta e devem ser evitados:
   - ficha 2532: por quanto tempo a pensão por morte é paga;
   - ficha 1203: com quanta antecedência reservar a passagem gratuita.

## Regras para a resposta esperada

- De 2 a 5 itens por pergunta, cada um uma frase curta e verificável.
- Cada item sai do texto da ficha. Nada que a ficha não diga.
- Os itens são o que um bom atendente precisa dizer para responder à dúvida, não um resumo da ficha.

## Formato da saída

Entregue um arquivo CSV para download (ou, se não for possível, um único bloco de código), sem nenhum comentário antes ou depois, com:

- separador `;` e esta primeira linha exatamente:
  `base_id;estrato;pergunta;servicos;fatos;tem_resposta;origem;autor`
- `base_id`: de `gpt37` a `gpt86`, na ordem das fichas do anexo;
- duas linhas por pergunta-base: uma com `estrato` = `formal` e outra com `informal`, as duas com os mesmos `servicos` e `fatos`;
- `servicos`: só o número da ficha (por exemplo, `2532`);
- `fatos`: os itens da resposta esperada separados por `|`;
- `tem_resposta` = `s`; `origem` = `llm`; `autor` = `PREENCHER`;
- não use `;` nem aspas dentro dos textos; cada linha do CSV numa linha só.

Antes de entregar, confira cada item da resposta contra o texto da ficha e apague os que não estiverem lá.
