# Como levar o projeto para o notebook da apresentação

Passo a passo para rodar a tela de demonstração no notebook (RTX 5050 de 8 GB, 32 GB de RAM), a partir do desktop onde o projeto foi feito (RTX 3060 de 12 GB). Escrito em 13/12/2026 e atualizado em 17/12/2026, depois que o repositório do GitHub foi recriado.

## O que muda no notebook, e por quê

- **A busca roda no processador, não na placa de vídeo.**
  - O modelo da busca (Qwen3-Embedding-4B) ocupa ~7,5 GB na placa, e a RTX 5050 tem 8 GB. Não cabe.
  - No processador ele usa ~16 GB de RAM, e o notebook tem 32 GB.
  - É o mesmo modelo, com o mesmo arquivo de vetores dos 627 trechos das fichas, então a busca dá o mesmo resultado do experimento.
  - Isso é ligado por uma linha no `.env`: `CIDADAO_BUSCA_DISPOSITIVO=cpu` (passo B9).
- **A placa fica só para a C4**, se vocês quiserem mostrá-la. O modelo pequeno com o QLoRA ocupa ~3 GB e cabe com folga. Como a busca não está na placa, a tela não precisa mais trocar os modelos a cada pergunta.
- **O PyTorch precisa ser outro.** A RTX 5050 é de uma geração nova (Blackwell) e só funciona com o PyTorch feito para o CUDA 12.8 ou mais novo ("cu128"). O do desktop é "cu126".

## O que vai pelo GitHub e o que vai pelo pendrive

O projeto vai pelo GitHub. Desde 17/12, o repositório https://github.com/gutobala/cidadao-gpt tem tudo numa versão limpa: código, Cartas, perguntas, resultados e documentos. O notebook baixa de lá (passo B4).

Algumas coisas **nunca** vão pelo git e precisam ir num pendrive ou HD externo:
- os modelos, grandes demais (7,6 GB cada);
- o `.env`, com as chaves da OpenAI e do DeepSeek;
- o arquivo de vetores da busca e o adaptador do QLoRA, que o `.gitignore` deixa de fora.

| O quê | Onde está no desktop | Tamanho | Precisa? |
|---|---|---|---|
| O projeto | GitHub (`gutobala/cidadao-gpt`) | 45 MB | sim |
| As chaves (`.env`) | `D:\IA Generativa\cidadaogpt-seguro\.env` | 1 KB | sim |
| O arquivo de vetores da busca | `D:\IA Generativa\cidadaogpt-seguro\cache\embeddings\qwen3-4b_7e142552902c07cd.npy` | 6 MB | sim |
| O adaptador do QLoRA | `D:\IA Generativa\cidadaogpt-seguro\modelos\qlora\` (só os arquivos, sem as subpastas) | 144 MB | só para mostrar a C4 |
| Modelo da busca | `C:\Users\gutob\.cache\huggingface\hub\models--Qwen--Qwen3-Embedding-4B` | 7,6 GB | sim |
| Modelo da C4 | `C:\Users\gutob\.cache\huggingface\hub\models--Qwen--Qwen3-4B-Instruct-2507` | 7,6 GB | só para mostrar a C4 |

Com a C4, o pendrive precisa ter pelo menos 32 GB; sem ela, 16 GB bastam.

**Não copie a pasta inteira do desktop.** O `.git` de lá guarda as versões antigas (as branches `main-antiga` e `perguntas-equipe-e-revisao`), que têm os PDFs de terceiros no histórico e não podem voltar para o GitHub.

**Sem pendrive:** os dois modelos podem ser baixados da internet no notebook. O programa baixa sozinho na primeira vez que precisar, mas são 7,6 GB cada, então faça isso em casa, nunca na hora da apresentação. O `.env`, o arquivo de vetores e o adaptador continuam precisando ir à mão. **Sem o arquivo de vetores, a busca recalcula os 627 trechos no processador, o que pode levar muito tempo.**

> **Cuidado:** o `.env` tem as chaves da OpenAI e do DeepSeek. Mantenha o pendrive com você e apague o `.env` dele depois da cópia.

---

## Parte A: no desktop (preparar o pendrive)

Todos os comandos são do PowerShell. Troque `E:` pela letra do pendrive.

**A1. Feche a tela de demonstração** (o Streamlit), se estiver aberta.

**A2. Copie para o pendrive o que não vai pelo git.** Tudo vai para a pasta `E:\cidadaogpt-extras`, com as mesmas subpastas do projeto:

```powershell
robocopy "D:\IA Generativa\cidadaogpt-seguro" "E:\cidadaogpt-extras" .env
robocopy "D:\IA Generativa\cidadaogpt-seguro\cache\embeddings" "E:\cidadaogpt-extras\cache\embeddings" qwen3-4b_7e142552902c07cd.npy
```

Só se for mostrar a C4, copie também o adaptador do QLoRA. Sem o `/E`, o robocopy copia só os arquivos da pasta, sem as subpastas de pontos de treino, que a tela não usa:

```powershell
robocopy "D:\IA Generativa\cidadaogpt-seguro\modelos\qlora" "E:\cidadaogpt-extras\modelos\qlora"
```

**A3. Copie o modelo da busca:**

```powershell
robocopy "$env:USERPROFILE\.cache\huggingface\hub\models--Qwen--Qwen3-Embedding-4B" "E:\modelos-hf\models--Qwen--Qwen3-Embedding-4B" /E
```

**A4. Só se for mostrar a C4,** copie também o modelo dela:

```powershell
robocopy "$env:USERPROFILE\.cache\huggingface\hub\models--Qwen--Qwen3-4B-Instruct-2507" "E:\modelos-hf\models--Qwen--Qwen3-4B-Instruct-2507" /E
```

**A5. Confira** se `E:\cidadaogpt-extras\` tem o `.env` e o arquivo `cache\embeddings\qwen3-4b_7e142552902c07cd.npy`. Para a C4, também o `modelos\qlora\adapter_model.safetensors`.

---

## Parte B: no notebook (montar e testar)

**B1. Ligue o notebook na tomada.** Na bateria, a placa de vídeo roda mais devagar.

**B2. Confira o driver da NVIDIA.** No PowerShell:

```powershell
nvidia-smi
```

Deve aparecer a "NVIDIA GeForce RTX 5050". Se o comando não existir ou o driver for antigo (versão menor que 570), atualize pelo aplicativo da NVIDIA antes de seguir.

**B3. Instale o Python 3.14 e o Git.** O Python vem do site python.org, na mesma versão do desktop. O Git vem do site git-scm.com; as opções que o instalador já traz marcadas servem. Depois, num PowerShell novo, confira:

```powershell
py -3.14 --version
git --version
```

**B4. Baixe o projeto do GitHub e junte os arquivos do pendrive.** No notebook, o projeto fica em `D:\Cursos\Mestrado\IA Generativa\cidadao-gpt`:

```powershell
git clone https://github.com/gutobala/cidadao-gpt.git "D:\Cursos\Mestrado\IA Generativa\cidadao-gpt"
robocopy "E:\cidadaogpt-extras" "D:\Cursos\Mestrado\IA Generativa\cidadao-gpt\cidadaogpt-seguro" /E
```

- Se o clone já foi feito, rode só o `robocopy`.
- No notebook, o pendrive pode ter outra letra. Confira no Explorador de Arquivos e troque o `E:` neste passo e no B5.
- O repositório é público: o download não pede senha.
- Se o notebook tiver uma cópia do projeto feita antes de 17/12, não use mais essa cópia: ela traz o histórico antigo do git.

**B5. Copie os modelos para a pasta onde o programa os procura:**

```powershell
robocopy "E:\modelos-hf" "$env:USERPROFILE\.cache\huggingface\hub" /E
```

**B6. Crie o ambiente do Python (o `.venv`).** No notebook, ele é criado sem reaproveitar o PyTorch do sistema:

```powershell
cd "D:\Cursos\Mestrado\IA Generativa\cidadao-gpt\cidadaogpt-seguro"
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

O esperado é algo como `2.11.0+cu128 True NVIDIA GeForce RTX 5050 Laptop GPU`. Se o pip disser que não encontrou o pacote, troque `cu128` por `cu130` no comando acima.

**B8. Instale o resto, nas versões do experimento.** O `-c versoes.txt` fixa cada biblioteca na versão usada na rodada de 11 e 12/12. Sem ele, o pip instala as mais novas, e o transformers mais novo muda o jeito de carregar os modelos:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt -c versoes.txt
.venv\Scripts\python.exe -m spacy download pt_core_news_sm
```

Só se for mostrar a C4, instale também:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-local.txt -c versoes.txt
```

**B9. Mande a busca para o processador.** Abra o arquivo `.env` (no Bloco de Notas) e acrescente, no fim, esta linha:

```
CIDADAO_BUSCA_DISPOSITIVO=cpu
```

**B10. Rode os testes.** Não gastam API nem placa de vídeo:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

O esperado é `109 passed`, com ou sem os pacotes da C4. Um dos testes confere se as bibliotecas da busca e da C4 carregam, sem abrir os modelos.

**B11. Teste a busca sozinha.** Também não gasta API:

```powershell
.venv\Scripts\python.exe -c "import time; from cidadaogpt.pipeline import Assistente; a=Assistente(); t=time.time(); r=a.buscador.buscar_servicos('perdi o emprego, como faço para receber o seguro?', k=3); print('tempo', round(time.time()-t,1), 's'); [print(i, d.get('nome','')) for i,s,d in r]"
```

O esperado é o serviço **1045, "Solicitar o Seguro-Desemprego"**, em primeiro lugar.
- O tempo inclui carregar o modelo; no desktop, com a placa de vídeo, deu 35 s. No processador deve demorar mais na primeira vez.
- **Se aparecer uma barra de progresso calculando os trechos (627 itens),** o arquivo de vetores não foi encontrado. Interrompa (Ctrl+C) e confira os passos A5 e B4.
- **Este é o primeiro teste da busca no processador:** ela não pôde ser testada no desktop, que não tem RAM livre suficiente. Anote o tempo.

**B12. Abra a tela.** O `cd` só é preciso num PowerShell novo, mas não atrapalha:

```powershell
cd "D:\Cursos\Mestrado\IA Generativa\cidadao-gpt\cidadaogpt-seguro"
.venv\Scripts\python.exe -m streamlit run app/app.py
```

Abra no navegador o endereço que aparecer (em geral, http://localhost:8501).
- Na aba **Comparar**, faça as perguntas da demo (gpt50, gpt60, gustavo04, aliendres13) e anote o tempo de cada uma.
- Cada pergunta custa uns centavos de dólar na OpenAI.
- Se for mostrar a C4, faça uma pergunta nela também. A primeira demora mais, porque carrega o modelo.

**B13 (recomendado). Trave a memória da placa,** como foi feito no desktop. No Painel de Controle da NVIDIA, em "Gerenciar configurações 3D" → "Configurações do programa", escolha o `python.exe` do Python 3.14 e ponha "CUDA - Política de retorno de memória do sistema" em **"Preferir sem retorno"**. Assim, se a placa encher, aparece um erro, em vez de tudo ficar 10 vezes mais lento sem aviso.

---

## Parte C: no dia da apresentação

- **Na véspera:** se algo mudou no desktop, rode `git pull` dentro de `D:\Cursos\Mestrado\IA Generativa\cidadao-gpt`. Depois, repita o passo B12 com as perguntas da demo.
- **Reserva:**
  - grave um vídeo da demo funcionando (no desktop ou no notebook) e leve-o no próprio notebook;
  - leve o celular para rotear a internet, porque a C3 precisa da OpenAI e a rede do IDP pode falhar.
- **Antes de começar:**
  - ligue o notebook na tomada e feche os programas pesados;
  - abra a tela e faça uma pergunta de aquecimento: a primeira carrega a busca e demora bem mais que as outras.

## Se algo der errado

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `git` não é reconhecido como comando | O Git não foi instalado, ou o PowerShell foi aberto antes da instalação | Instale o Git (B3) e abra um PowerShell novo |
| O `git clone` diz que a pasta já existe | A pasta `cidadao-gpt` já existe em `D:\Cursos\Mestrado\IA Generativa` | Se o clone já foi feito, siga para o `robocopy` do B4. Se for uma cópia antiga, renomeie-a e refaça o B4 |
| `torch.cuda.is_available()` dá `False` | PyTorch errado ou driver antigo | Refaça o B7 com `cu128` (ou `cu130`) e confira o driver (B2) |
| Erro "no kernel image is available for execution on the device" | PyTorch cu126, sem suporte à RTX 5050 | Refaça o B7 |
| A busca recalcula 627 trechos | O arquivo de vetores não foi copiado | Copie `cache\embeddings\qwen3-4b_7e142552902c07cd.npy` do pendrive (A2 e B4) |
| A busca tenta baixar o modelo | O modelo não está em `%USERPROFILE%\.cache\huggingface\hub` | Refaça o B5 |
| Erro de memória da GPU ("CUDA out of memory") | Falta a linha do B9 no `.env` | Acrescente `CIDADAO_BUSCA_DISPOSITIVO=cpu` e reabra a tela |
| Erro de chave da OpenAI | O `.env` não foi copiado | Copie o `.env` do pendrive para `cidadaogpt-seguro\` (A2 e B4) |
| A C4 diz "Adaptador QLoRA não encontrado" | A pasta `modelos\qlora` não foi copiada | Copie o adaptador (A2 e B4). Não rode o treino que a mensagem sugere: ele leva horas |
| A C4 dá erro no `bitsandbytes` | Pacotes da C4 não instalados | Rode o `requirements-local.txt` (B8) |
| O console da tela repete "No module named 'torchvision'" | O vigia de arquivos do Streamlit importa partes do transformers que o projeto não usa. Não afeta as respostas | `git pull`: o arquivo `.streamlit/config.toml` desliga o vigia. Ou abra a tela com `--server.fileWatcherType none` no fim do comando do B12 |
| O console da tela mostra "Exception in ASGI application" ("Expected ASGI message 'http.response.start'") | Servidor web da tela (starlette) mais novo que o do experimento | `git pull` e refaça o B8 com o `-c versoes.txt`: desde 17/12 o arquivo fixa também as dependências |
| Erro com `kernels` (por exemplo, "Either a revision or a version must be specified"), ou a C4 tenta baixar `kernels-community` | Bibliotecas mais novas que as do experimento: o B8 rodou sem o `-c versoes.txt` | Refaça o B8 com o `-c versoes.txt` e rode `.venv\Scripts\python.exe -m pip uninstall -y kernels` |

## Depois

Se algo mudar numa das máquinas, leve a mudança para a outra pelo GitHub: commit e push de um lado, `git pull` do outro. Os modelos, o `.env`, o arquivo de vetores e o adaptador não mudam e não precisam ir de novo.

No desktop, use só a `main`. As branches `main-antiga` e `perguntas-equipe-e-revisao` guardam o histórico antigo, com os PDFs, e nunca devem ser enviadas ao GitHub.
