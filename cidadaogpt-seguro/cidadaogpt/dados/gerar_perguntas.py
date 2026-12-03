"""Gera perguntas candidatas a partir das fichas, para a equipe revisar (produção mista, seção 4).

Para cada serviço sorteado, o LLM comercial escreve uma pergunta formal, a versão
informal da mesma dúvida e os fatos que a resposta precisa conter, tirados só da
ficha. Também gera perguntas sem resposta na base (fora do recorte). A saída é
uma planilha no mesmo formato da equipe (origem = llm), que deve ser revisada
antes de entrar em `importar`.

Uso:
    python -m cidadaogpt.dados.gerar_perguntas --n 80 --sem-resposta 15 --saida eval/perguntas_llm.csv
"""

from __future__ import annotations

import argparse
import csv
import random
from collections import defaultdict
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.dados.perguntas import COLUNAS
from cidadaogpt.llm import OpenAILLM, esquema_estrito

INSTRUCOES = """Você ajuda a montar um conjunto de teste de um assistente sobre serviços públicos.
A partir da ficha de um serviço (Carta de Serviços do gov.br), escreva UMA dúvida realista de um cidadão:
- "formal": a dúvida em português padrão, sem citar o nome oficial exato do serviço;
- "informal": a MESMA dúvida como alguém com pouca escolaridade escreveria no celular (gírias, termos
  populares, sem nomes oficiais), mas sem erros de ortografia propositais;
- "fatos": de 2 a 4 fatos curtos e verificáveis que uma resposta correta precisa conter (documentos,
  prazos, custos, canais, requisitos), copiados da ficha. Nada que não esteja na ficha."""

INSTRUCOES_SEM_RESPOSTA = """Escreva uma dúvida realista de um cidadão sobre o tema indicado, que NÃO é atendido
pelo INSS, pelo Ministério do Trabalho, pelo MDS nem pela Caixa no programa social em questão.
- "formal": em português padrão;
- "informal": a mesma dúvida como alguém com pouca escolaridade escreveria no celular."""

ESQUEMA = esquema_estrito({"formal": {"type": "string"}, "informal": {"type": "string"},
                           "fatos": {"type": "array", "items": {"type": "string"}}})
ESQUEMA_SEM = esquema_estrito({"formal": {"type": "string"}, "informal": {"type": "string"}})

TEMAS_FORA = ["IPTU", "saque-aniversário do FGTS", "IPVA", "passaporte", "título de eleitor", "multa de trânsito",
              "matrícula em escola estadual", "imposto de renda", "CNH", "registro de imóvel", "vacina em posto de saúde",
              "Fies", "Enem", "conta de luz", "aposentadoria de servidor estadual", "regras de transição detalhadas "
              "da reforma da Previdência para um caso específico"]


def main() -> None:
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n", type=int, default=80, help="perguntas-base com resposta")
    parser.add_argument("--sem-resposta", type=int, default=15)
    parser.add_argument("--saida", type=Path, default=config.DIR_EVAL / "perguntas_llm.csv")
    parser.add_argument("--prefixo", default="g")
    args = parser.parse_args()

    llm = OpenAILLM(config.MODELO_GERADOR, temperatura=0.7)
    trechos = gerar_trechos(carregar_servicos(config.snapshot()))
    por_servico = defaultdict(list)
    for t in trechos:
        por_servico[t["servico_id"]].append(t)
    rng = random.Random(config.SEMENTE)
    sorteados = rng.sample(sorted(por_servico), min(args.n, len(por_servico)))

    linhas = []
    for i, sid in enumerate(sorteados, 1):
        ficha = "\n\n".join(t["texto"] for t in por_servico[sid])
        dados = llm.gerar(INSTRUCOES, f"Ficha do serviço {sid}:\n{ficha}", esquema=ESQUEMA).json()
        base = f"{args.prefixo}{i:03d}"
        fatos = " | ".join(dados["fatos"])
        linhas += [[base, "formal", dados["formal"], sid, fatos, "s", "llm", llm.nome],
                   [base, "informal", dados["informal"], sid, fatos, "s", "llm", llm.nome]]
        print(f"[{i}/{len(sorteados)}] {sid}: {dados['formal']}", flush=True)
    for j in range(args.sem_resposta):
        tema = TEMAS_FORA[j % len(TEMAS_FORA)]
        dados = llm.gerar(INSTRUCOES_SEM_RESPOSTA, f"Tema: {tema}", esquema=ESQUEMA_SEM).json()
        base = f"{args.prefixo}s{j + 1:03d}"
        linhas += [[base, "formal", dados["formal"], "", "", "n", "llm", llm.nome],
                   [base, "informal", dados["informal"], "", "", "n", "llm", llm.nome]]

    with args.saida.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLUNAS)
        w.writerows(linhas)
    print(f"{len(linhas)} perguntas candidatas em {args.saida}. Revise antes de importar.")


if __name__ == "__main__":
    main()
