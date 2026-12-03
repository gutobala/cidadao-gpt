"""Treina o adaptador QLoRA (Dettmers et al., 2023) do modelo aberto para a condição C4.

Cada exemplo reproduz exatamente a tarefa da geração RAG (mesmas instruções e o
mesmo formato de trechos de `geracao.py`): o prompt traz os trechos do serviço
mais dois trechos de outros serviços (como numa busca real) e a pergunta; a
saída é o JSON {"resposta", "responde", "servicos_usados"}. A perda é calculada
só sobre a saída.

Configuração para a RTX 3060 (12 GB): base em 4 bits NF4, LoRA r=16 em todas as
projeções lineares, lote 1 com acumulação 8, checkpointing de gradiente.

Uso:
    python -m cidadaogpt.ajuste.treinar_qlora [--epocas 2] [--max-exemplos N]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
from collections import defaultdict
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.ajuste.gerar_pares import PARES
from cidadaogpt.geracao import PERSONA, REGRAS_RAG, formatar_trechos


def montar_exemplos(pares: list[dict], trechos: list[dict], semente: int = config.SEMENTE) -> list[dict]:
    por_servico = defaultdict(list)
    for t in trechos:
        por_servico[t["servico_id"]].append(t)
    rng = random.Random(semente)
    servicos = sorted(por_servico)
    instrucoes = f"{PERSONA}\n\n{REGRAS_RAG}"
    exemplos = []
    for p in pares:
        proprios = por_servico[p["servico_id"]][:3]
        outros = [rng.choice(por_servico[rng.choice(servicos)]) for _ in range(2)]
        contexto = proprios + outros
        rng.shuffle(contexto)
        saida = {"resposta": p["resposta"], "responde": p["responde"],
                 "servicos_usados": [p["servico_id"]] if p["responde"] else []}
        exemplos.append({
            "prompt": [{"role": "system", "content": instrucoes},
                       {"role": "user", "content": f"Trechos das Cartas de Serviços:\n\n{formatar_trechos(contexto)}"
                                                   f"\n\nPergunta do cidadão:\n{p['pergunta']}"}],
            "completion": [{"role": "assistant", "content": json.dumps(saida, ensure_ascii=False)}],
        })
    return exemplos


def main() -> None:
    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    from cidadaogpt.avaliacao.metricas import ler_jsonl
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--modelo", default=config.MODELO_ABERTO)
    parser.add_argument("--epocas", type=float, default=2)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--max-exemplos", type=int, default=None)
    parser.add_argument("--max-passos", type=int, default=-1, help="para teste rápido")
    parser.add_argument("--saida", default=str(config.ADAPTADOR_QLORA))
    parser.add_argument("--pares", type=Path, default=PARES)
    args = parser.parse_args()

    pares = ler_jsonl(args.pares)
    if not pares:
        raise SystemExit(f"Sem pares em {args.pares}; rode python -m cidadaogpt.ajuste.gerar_pares")
    exemplos = montar_exemplos(pares, gerar_trechos(carregar_servicos(config.snapshot())))
    if args.max_exemplos:
        exemplos = exemplos[:args.max_exemplos]
    dados = Dataset.from_list(exemplos).train_test_split(test_size=0.05, seed=config.SEMENTE)

    tokenizer = AutoTokenizer.from_pretrained(args.modelo)
    modelo = AutoModelForCausalLM.from_pretrained(
        args.modelo, device_map="auto", dtype=torch.bfloat16,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                               bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True))
    lora = LoraConfig(r=args.rank, lora_alpha=2 * args.rank, lora_dropout=0.05, task_type="CAUSAL_LM",
                      target_modules="all-linear")
    treino = SFTConfig(
        output_dir=args.saida, num_train_epochs=args.epocas, max_steps=args.max_passos,
        per_device_train_batch_size=1, gradient_accumulation_steps=8, learning_rate=args.lr,
        lr_scheduler_type="cosine", warmup_ratio=0.03, logging_steps=10, eval_strategy="epoch",
        save_strategy="no", bf16=True, gradient_checkpointing=True, max_length=3072,
        completion_only_loss=True, report_to=[], seed=config.SEMENTE,
    )
    trainer = SFTTrainer(model=modelo, args=treino, train_dataset=dados["train"], eval_dataset=dados["test"],
                         processing_class=tokenizer, peft_config=lora)
    inicio = dt.datetime.now()
    resultado = trainer.train()
    trainer.save_model(args.saida)
    tokenizer.save_pretrained(args.saida)
    avaliacao = trainer.evaluate()
    info = {"modelo_base": args.modelo, "n_treino": len(dados["train"]), "n_validacao": len(dados["test"]),
            "epocas": args.epocas, "lr": args.lr, "rank": args.rank, "alpha": 2 * args.rank,
            "inicio": inicio.isoformat(timespec="seconds"), "fim": dt.datetime.now().isoformat(timespec="seconds"),
            "perda_treino": resultado.training_loss, "perda_validacao": avaliacao.get("eval_loss"),
            "historico": trainer.state.log_history}
    with open(f"{args.saida}/treino.json", "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    print(f"Adaptador salvo em {args.saida} (perda de validação {avaliacao.get('eval_loss')})")


if __name__ == "__main__":
    main()
