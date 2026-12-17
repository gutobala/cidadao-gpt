"""Gera os pares de ajuste fino (seção 4): 5 a 10 perguntas por serviço, com respostas em
linguagem simples escritas a partir da ficha, no mesmo formato JSON da geração da C3.

Os pares NÃO saem do GPT: as políticas de uso da OpenAI proíbem usar as saídas dela para
produzir, filtrar ou validar dados de treino de um modelo alternativo (conferido em 04/12/2026 e
confirmado pelo suporte em 06/12/2026). Saem do DeepSeek, cujos termos da API permitem treinar
outros modelos com as saídas (seção 4.2), ou de um modelo aberto local.

Também cria ~10% de exemplos negativos (trechos de outro serviço, "responde": false),
para o modelo aprender a dizer que não encontrou. Pares parecidos com qualquer pergunta do
conjunto de referência (validação ou teste) são descartados (sobreposição de palavras ≥ 0,5):
importe as perguntas antes (python -m cidadaogpt.dados.perguntas importar ...).

Uso:
    python -m cidadaogpt.ajuste.gerar_pares --deepseek <modelo> --limite 5 --saida data/ajuste/teste.jsonl
    python -m cidadaogpt.ajuste.gerar_pares --deepseek <modelo> --por-servico 7
    python -m cidadaogpt.ajuste.gerar_pares --local Qwen/Qwen3-14B --por-servico 7
    python -m cidadaogpt.ajuste.gerar_pares --amostra-revisao 100      # CSV para a equipe revisar
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import random
import re
from collections import defaultdict
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.busca import tokenizar
from cidadaogpt.geracao import PERSONA
from cidadaogpt.llm import DeepSeekLLM, LocalLLM, esquema_estrito

DIR_AJUSTE = config.RAIZ / "data" / "ajuste"
PARES = DIR_AJUSTE / "pares.jsonl"

INSTRUCOES = PERSONA + """

Você vai preparar exemplos de treino. A partir da ficha de um serviço, escreva {n} perguntas diferentes que
cidadãos fariam e, para cada uma, a resposta ideal em linguagem simples, usando SOMENTE a ficha.

Perguntas:
- Pelo menos metade descreve a situação concreta de quem pergunta (quem é, o que aconteceu, o que quer
  resolver), em vez de perguntar sobre o serviço em geral.
- Varie o registro de verdade: algumas formais, como num formulário de atendimento; outras como uma
  mensagem de WhatsApp, com as palavras do cidadão e sem o nome oficial do serviço.
- Varie os assuntos (quem tem direito, documentos, prazos, canais, etapas, exceções); no máximo uma
  pergunta sobre custo.

Respostas:
- Responda direto ao cidadão. Não escreva "a ficha diz" nem cite "a ficha"; a informação é do serviço.
- Não acrescente conselhos ou informações que não estejam na ficha.
- Se a ficha não responde a uma parte da dúvida, diga que as Cartas de Serviços consultadas não trazem
  essa informação e indique o canal de contato do serviço.
Escreva perguntas e respostas em português do Brasil, como um brasileiro escreveria; não use português de
Portugal."""

ESQUEMA = esquema_estrito({"pares": {"type": "array", "items": esquema_estrito({
    "pergunta": {"type": "string"}, "resposta": {"type": "string"}})}})

# Ideogramas chineses e japoneses, kana, hangul e formas de largura total: um defeito conhecido
# de modelos treinados com muito chinês é trocar de língua no meio do texto.
ESCRITA_ASIATICA = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯豈-﫿＀-￯]")


def tem_escrita_asiatica(texto: str) -> bool:
    return bool(ESCRITA_ASIATICA.search(texto))


def limpar(texto: str) -> str:
    """Às vezes o modelo escapa duas vezes a quebra de linha e "\\n" chega como texto."""
    return texto.replace("\\n", "\n").strip()


def sobreposicao(a: str, b: str) -> float:
    ta, tb = set(tokenizar(a)), set(tokenizar(b))
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def main() -> None:
    from cidadaogpt.avaliacao.metricas import ler_jsonl
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--por-servico", type=int, default=7)
    gerador = parser.add_mutually_exclusive_group()
    gerador.add_argument("--deepseek", metavar="MODELO", help="modelo do DeepSeek (API) que gera os pares")
    gerador.add_argument("--local", metavar="MODELO", help="modelo aberto local que gera os pares")
    parser.add_argument("--temperatura", type=float, default=1.0, help="só para o DeepSeek")
    parser.add_argument("--limite", type=int, default=None, metavar="N", help="gera só os N primeiros serviços")
    parser.add_argument("--saida", type=Path, default=PARES)
    parser.add_argument("--amostra-revisao", type=int, default=None, metavar="N")
    args = parser.parse_args()
    DIR_AJUSTE.mkdir(parents=True, exist_ok=True)

    if args.amostra_revisao:
        pares = ler_jsonl(PARES)
        amostra = random.Random(config.SEMENTE).sample(pares, min(args.amostra_revisao, len(pares)))
        destino = DIR_AJUSTE / "amostra_revisao.csv"
        with destino.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["id", "servico_id", "pergunta", "resposta", "aprovado (s/n)", "observacao"])
            for p in amostra:
                w.writerow([p["id"], p["servico_id"], p["pergunta"], p["resposta"], "", ""])
        print(f"Amostra para revisão em {destino}")
        return

    if not (args.deepseek or args.local):
        parser.error("escolha --deepseek MODELO ou --local MODELO (o GPT não pode gerar pares de treino)")
    # Filtro contra todo o conjunto de referência: a validação também calibra o sistema.
    referencia = [p["pergunta"] for p in ler_jsonl(config.PERGUNTAS)]
    if not referencia:
        parser.error(f"{config.PERGUNTAS} não existe ou está vazio: importe as perguntas antes, "
                     "senão o filtro de semelhança não descarta nada")
    llm = DeepSeekLLM(args.deepseek, temperatura=args.temperatura) if args.deepseek else LocalLLM(args.local)
    trechos = gerar_trechos(carregar_servicos(config.snapshot()))
    por_servico = defaultdict(list)
    for t in trechos:
        por_servico[t["servico_id"]].append(t)
    servicos = sorted(por_servico)[: args.limite]
    feitos = {p["servico_id"] for p in ler_jsonl(args.saida)}
    descartados = descartados_lingua = tokens_entrada = tokens_saida = 0
    falhas: list[str] = []
    # O DeepSeek Pro raciocina antes de responder, e o raciocínio conta no limite (e no custo).
    max_tokens = 16000 if args.deepseek else 6000
    with args.saida.open("a", encoding="utf-8") as saida:
        for i, sid in enumerate(servicos, 1):
            if sid in feitos:
                continue
            ficha = "\n\n".join(t["texto"] for t in por_servico[sid])
            try:
                resposta = llm.gerar(INSTRUCOES.format(n=args.por_servico), f"Ficha do serviço {sid}:\n{ficha}",
                                     esquema=ESQUEMA, max_tokens=max_tokens)
                dados = resposta.json()
            except (RuntimeError, ValueError) as erro:  # resposta cortada ou sem JSON: segue e refaz depois
                falhas.append(sid)
                print(f"[{i}/{len(servicos)}] {sid}: FALHOU ({erro})", flush=True)
                continue
            tokens_entrada += resposta.tokens_entrada
            tokens_saida += resposta.tokens_saida
            # Sorteio dos negativos por serviço: o resultado não muda se a geração for retomada no meio.
            rng = random.Random(f"{config.SEMENTE}-{sid}")
            for j, par in enumerate(dados.get("pares", [])):
                par = {k: limpar(par[k]) for k in ("pergunta", "resposta")}
                if tem_escrita_asiatica(par["pergunta"] + par["resposta"]):
                    descartados_lingua += 1
                    continue
                if any(sobreposicao(par["pergunta"], q) >= 0.5 for q in referencia):
                    descartados += 1
                    continue
                registro = {"id": f"{sid}-{j}", "servico_id": sid, "pergunta": par["pergunta"],
                            "resposta": par["resposta"], "responde": True, "gerador": resposta.modelo,
                            "parametros": resposta.parametros, "gerado_em": dt.date.today().isoformat()}
                saida.write(json.dumps(registro, ensure_ascii=False) + "\n")
                if rng.random() < 0.10:  # negativo: mesma pergunta, ficha de outro serviço
                    outro = rng.choice([s for s in por_servico if s != sid])
                    saida.write(json.dumps({**registro, "id": f"{sid}-{j}-neg", "servico_id": outro,
                                            "servico_da_pergunta": sid, "responde": False,
                                            "resposta": "Não encontrei essa informação nas Cartas de Serviços "
                                                        "consultadas."}, ensure_ascii=False) + "\n")
            saida.flush()
            print(f"[{i}/{len(servicos)}] {sid}: {len(dados.get('pares', []))} pares "
                  f"({resposta.latencia_s:.0f} s)", flush=True)
    print(f"Pares em {args.saida}; {descartados} descartados por semelhança com o conjunto de referência "
          f"e {descartados_lingua} por trechos em escrita asiática.")
    print(f"Tokens nesta execução: {tokens_entrada} de entrada e {tokens_saida} de saída (com o raciocínio).")
    if falhas:
        print(f"{len(falhas)} serviços falharam ({', '.join(falhas)}): rode o mesmo comando de novo para refazê-los.")


if __name__ == "__main__":
    main()
