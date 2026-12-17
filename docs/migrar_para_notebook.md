# Como levar o projeto para o notebook da apresentação

Passo a passo para rodar a tela de demonstração no notebook (RTX 5050 de 8 GB, 32 GB de RAM), a partir do desktop onde o projeto foi feito (RTX 3060 de 12 GB). Escrito em 13/12/2026.

## O que muda no notebook, e por quê

- **A busca roda no processador, não na placa de vídeo.**
  - O modelo da busca (Qwen3-Embedding-4B) ocupa ~7,5 GB na placa, e a RTX 5050 tem 8 GB. Não cabe.
  - No processador ele usa ~16 GB de RAM, e o notebook tem 32 GB.
  - É o mesmo modelo, com o mesmo arquivo de vetores das 627 fichas, então a busca dá o mesmo resultado do experimento.
  - Isso é ligado por uma linha no `.env`: `CIDADAO_BUSCA_DISPOSITIVO=cpu` (passo B9).
- **A placa fica só para a C4**, se vocês quiserem mostrá-la. O modelo pequeno com o QLoRA ocupa ~3 GB e cabe com folga. Como a busca não está na placa, a tela não precisa mais trocar os modelos a cada pergunta.
- **O PyTorch precisa ser outro.** A RTX 5050 é de uma geração nova (Blackwell) e só funciona com o PyTorch feito para o CUDA 12.8 ou mais novo ("cu128"). O do desktop é "cu126".

## O que vai pelo git e o que não vai

Os modelos **nunca** vão pelo git: são grandes demais (7,6 GB cada) e o `.gitignore` os deixa de fora. O mesmo vale para a chave da OpenAI (`.env`), o arquivo de vetores da busca e o adaptador do QLoRA.

Por isso, o caminho mais simples é **levar tudo num pendrive ou HD externo de pelo menos 32 GB**: o projeto inteiro (com o git dentro) e os modelos. Assim não é preciso baixar nada no notebook, a não ser os programas.

| O quê | Onde está no desktop | Tamanho | Precisa? |
|---|---|---|---|
| O projeto (código, Cartas, resultados, `.git`, `.env`, vetores da busca, adaptador do QLoRA) | `D:\IA Generativa` (sem a pasta `.venv`) | 2,3 GB | sim |
| Modelo da busca | `C:\Users\gutob\.cache\huggingface\hub\models--Qwen--Qwen3-Embedding-4B` | 7,6 GB | sim |
| Modelo da C4 | `C:\Users\gutob\.cache\huggingface\hub\models--Qwen--Qwen3-4B-Instruct-2507` | 7,6 GB | só para mostrar a C4 |

**Sem pendrive:** os dois modelos podem ser baixados da internet no notebook. O programa baixa sozinho na primeira vez que precisar, mas são 7,6 GB cada, então faça isso em casa, nunca na hora da apresentação. O projeto, nesse caso, pode ir pelo GitHub. Mas o `.env`, o arquivo de vetores (`cache/embeddings/qwen3-4b_1c73720d8bb171e0.npy`) e o adaptador (`modelos/qlora/`) continuam precisando ir à mão. **Sem o arquivo de vetores, a busca recalcula as 627 fichas no processador, o que pode levar muito tempo.**

> **Cuidado:** o `.env` tem as chaves da OpenAI e do DeepSeek. Mantenha o pendrive com você e apague o `.env` dele depois da cópia.

---

## Parte A: no desktop (preparar o pendrive)

Todos os comandos são do PowerShell. Troque `E:` pela letra do pendrive.

**A1. Feche a tela de demonstração** (o Streamlit), se estiver aberta.

**A2. Copie o projeto, sem a pasta `.venv`.** O `.venv` não serve no notebook, porque guarda os caminhos do desktop; ele é recriado no passo B6.

```powershell
robocopy "D:\IA Generativa" "E:\IA Generativa" /E /XD .venv __pycache__ .pytest_cache
```

**A3. Copie o modelo da busca:**

```powershell
robocopy "$env:USERPROFILE\.cache\huggingface\hub\models--Qwen--Qwen3-Embedding-4B" "E:\modelos-hf\models--Qwen--Qwen3-Embedding-4B" /E
```

**A4. Só se for mostrar a C4,** copie também o modelo dela:

```powershell
robocopy "$env:USERPROFILE\.cache\huggingface\hub\models--Qwen--Qwen3-4B-Instruct-2507" "E:\modelos-hf\models--Qwen--Qwen3-4B-Instruct-2507" /E
```

**A5. Confira** se `E:\IA Generativa\cidadaogpt-seguro\` tem o `.env`, a pasta `cache\embeddings\` e a pasta `modelos\qlora\`.

---

## Parte B: no notebook (montar e testar)

**B1. Ligue o notebook na tomada.** Na bateria, a placa de vídeo roda mais devagar.

**B2. Confira o driver da NVIDIA.** No PowerShell:

```powershell
nvidia-smi
```

Deve aparecer a "NVIDIA GeForce RTX 5050". Se o comando não existir ou o driver for antigo (versão menor que 570), atualize pelo aplicativo da NVIDIA antes de seguir.

**B3. Instale o Python 3.14**, a mesma versão do desktop, pelo site python.org. Depois confira:

```powershell
py -3.14 --version
```

**B4. Copie o projeto do pendrive.** Pode ser para qualquer pasta; aqui vamos usar `C:\IA Generativa`:

```powershell
robocopy "E:\IA Generativa" "C:\IA Generativa" /E
```

**B5. Copie os modelos para a pasta onde o programa os procura:**

```powershell
robocopy "E:\modelos-hf" "$env:USERPROFILE\.cache\huggingface\hub" /E
```

**B6. Crie o ambiente do Python (o `.venv`).** No notebook, ele é criado sem reaproveitar o PyTorch do sistema:

```powershell
cd "C:\IA Generativa\cidadaogpt-seguro"
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
```

**B7. Instale o PyTorch para a RTX 5050** (cu128). Instale-o **antes** dos outros pacotes, senão o pip baixa uma versão que não serve:

```powershell
.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cu128
```

Confira se ele enxerga a placa:

```powershell
.venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

O esperado é algo como `2.12.1+cu128 True NVIDIA GeForce RTX 5050 Laptop GPU`. Se o pip disser que não encontrou o pacote, troque `cu128` por `cu130` no comando acima.

**B8. Instale o resto:**

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m spacy download pt_core_news_sm
```

Só se for mostrar a C4, instale também:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-local.txt
```

**B9. Mande a busca para o processador.** Abra o arquivo `.env` (no Bloco de Notas) e acrescente, no fim, esta linha:

```
CIDADAO_BUSCA_DISPOSITIVO=cpu
```

**B10. Rode os testes.** Não gastam API nem placa de vídeo:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

O esperado é `107 passed`.

**B11. Teste a busca sozinha.** Também não gasta API:

```powershell
.venv\Scripts\python.exe -c "import time; from cidadaogpt.pipeline import Assistente; a=Assistente(); t=time.time(); r=a.buscador.buscar_servicos('perdi o emprego, como faço para receber o seguro?', k=3); print('tempo', round(time.time()-t,1), 's'); [print(i, d.get('nome','')) for i,s,d in r]"
```

O esperado é o serviço **1045, "Solicitar o Seguro-Desemprego"**, em primeiro lugar.
- O tempo inclui carregar o modelo; no desktop, com a placa de vídeo, deu 35 s. No processador deve demorar mais na primeira vez.
- **Se aparecer uma barra de progresso calculando os trechos (627 itens),** o arquivo de vetores não foi encontrado. Interrompa (Ctrl+C) e confira o passo A5.
- **Este é o primeiro teste da busca no processador:** ela não pôde ser testada no desktop, que não tem RAM livre suficiente. Anote o tempo.

**B12. Abra a tela:**

```powershell
.venv\Scripts\python.exe -m streamlit run app/app.py
```

Abra no navegador o endereço que aparecer (em geral, http://localhost:8501).
- Na aba **Comparar**, faça as perguntas da demo (gpt50, gpt60, gustavo04, aliendres13) e anote o tempo de cada uma.
- Cada pergunta custa uns centavos de dólar na OpenAI.
- Se for mostrar a C4, faça uma pergunta nela também. A primeira demora mais, porque carrega o modelo.

**B13 (recomendado). Trave a memória da placa,** como foi feito no desktop. No Painel de Controle da NVIDIA, em "Gerenciar configurações 3D" → "Configurações do programa", escolha o `python.exe` do Python 3.14 e ponha "CUDA - Política de retorno de memória do sistema" em **"Preferir sem retorno"**. Assim, se a placa encher, aparece um erro, em vez de tudo ficar 10 vezes mais lento sem aviso.

---

## Parte C: no dia da apresentação

- **Na véspera:** repita o passo B12 com as perguntas da demo.
- **Reserva:**
  - grave um vídeo da demo funcionando (no desktop ou no notebook) e leve-o no próprio notebook;
  - leve o celular para rotear a internet, porque a C3 precisa da OpenAI e a rede do IDP pode falhar.
- **Antes de começar:**
  - ligue o notebook na tomada e feche os programas pesados;
  - abra a tela e faça uma pergunta de aquecimento: a primeira carrega a busca e demora bem mais que as outras.

## Se algo der errado

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `torch.cuda.is_available()` dá `False` | PyTorch errado ou driver antigo | Refaça o B7 com `cu128` (ou `cu130`) e confira o driver (B2) |
| Erro "no kernel image is available for execution on the device" | PyTorch cu126, sem suporte à RTX 5050 | Refaça o B7 |
| A busca recalcula 627 trechos | O arquivo de vetores não foi copiado | Copie `cache\embeddings\qwen3-4b_1c73720d8bb171e0.npy` do pendrive |
| A busca tenta baixar o modelo | O modelo não está em `%USERPROFILE%\.cache\huggingface\hub` | Refaça o B5 |
| Erro de memória da GPU ("CUDA out of memory") | Falta a linha do B9 no `.env` | Acrescente `CIDADAO_BUSCA_DISPOSITIVO=cpu` e reabra a tela |
| Erro de chave da OpenAI | O `.env` não foi copiado | Copie o `.env` do pendrive para `cidadaogpt-seguro\` |
| A C4 dá erro no `bitsandbytes` | Pacotes da C4 não instalados | Rode o `requirements-local.txt` (B8) |

## Depois

Se algo for mudado no notebook (ou no desktop), leve a mudança para a outra máquina pelo git (commit, push e pull) ou copie de novo os arquivos alterados. Os modelos e o `.env` não mudam e não precisam ir de novo.
