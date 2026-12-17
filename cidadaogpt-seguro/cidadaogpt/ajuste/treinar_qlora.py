"""Treina o adaptador QLoRA (Dettmers et al., 2023) do modelo aberto para a condição C4.

Cada exemplo reproduz exatamente a tarefa da geração RAG (mesmas instruções e o
mesmo formato de trechos de `geracao.py`): o prompt traz a pergunta e o contexto,
e a saída é o JSON {"resposta", "responde", "servicos_usados"}. A perda é
calculada só sobre a saída.

O contexto traz SEMPRE o serviço inteiro de onde o par saiu: os pares foram
escritos a partir da ficha inteira, e um contexto com só parte dela ensinaria o
modelo a afirmar o que não está no contexto. Os outros serviços do contexto
imitam uma busca real: nos pares respondidos, os mais parecidos com a pergunta
pelo BM25. Nos negativos, todos os serviços do contexto são sorteados entre os de
OUTRO órgão: na revisão humana, um negativo com outra ficha do mesmo órgão (INSS)
ainda respondia a uma pergunta genérica sobre o Meu INSS. Com a entrega
"fichas" o contexto tem as mesmas K_FICHAS fichas da geração; com "trechos", o
serviço inteiro em trechos mais o melhor trecho de cada outro serviço.

Os pares reprovados na revisão humana (data/ajuste/amostra_revisao_validada.csv)
ficam fora do treino. Os pares cuja resposta já começa dizendo que as Cartas não
trazem a informação contam como recusa ("responde": false): falta a informação
principal, e a regra da geração manda recusar. Um terço das perguntas é trocado
pela versão com erros de ortografia, com as mesmas regras do estrato "com ruído"
do teste (dados/ruido.py), porque nenhum par gerado tem esses erros. O arquivo dos
pares não é alterado.

Com --revisao, o treino ganha os exemplos da revisão da CoVe (exemplos_revisao):
as instruções e a entrada são as de `geracao.revisar`, e o rascunho e a lista de
problemas descontam do orçamento do contexto.

Configuração para a RTX 3060 (12 GB): base em 4 bits NF4, LoRA r=16 em todas as
projeções lineares, lote 1 com acumulação 8, checkpointing de gradiente.

Uso:
    python -m cidadaogpt.ajuste.treinar_qlora [--epocas 2] [--max-exemplos N] [--dificeis | --revisao] [--retomar]

Salva um ponto a cada SALVAR_A_CADA passos em --saida; se o treino parar, rode de novo com --retomar.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import random
import re
from collections import defaultdict
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.ajuste.gerar_pares import DIR_AJUSTE, PARES
from cidadaogpt.busca import BM25
from cidadaogpt.dados.ruido import ruido
from cidadaogpt.geracao import ESQUEMA_RAG, PERSONA, REGRAS_RAG, entrada_revisao, formatar_trechos, instrucoes_revisao
from cidadaogpt.llm import instrucoes_locais
from cidadaogpt.trechos import ficha_inteira

# Teto do contexto em caracteres. O serviço de onde o par saiu entra sempre (a maior ficha tem ~2.800 tokens);
# os outros entram se couberem. Com 12.000, o maior exemplo (instruções, contexto, pergunta e resposta) tem
# ~4.400 tokens, abaixo de MAX_TOKENS. Na GPU de 12 GB, o pico foi de 7,4 GB nos exemplos mais longos, com a
# atenção corrigida por llm.atencao_sem_gqa_sem_flash (medição de 08/12/2026); sem a correção, passava de 12 GB.
ORCAMENTO_CONTEXTO = 12_000
ADAPTADOR_DIFICEIS = config.DIR_MODELOS / "qlora-dificeis"  # o treino com recusas difíceis não apaga o atual
ADAPTADOR_REVISAO = config.DIR_MODELOS / "qlora-revisao"  # nem o treino com exemplos de revisão
SALVAR_A_CADA = 50  # passos (de 8 exemplos) entre pontos de salvamento, para retomar um treino interrompido
MAX_TOKENS = 4608
REVISAO = DIR_AJUSTE / "amostra_revisao_validada.csv"
FRACAO_RUIDO = 1 / 3  # a mesma proporção do estrato "com ruído" no teste


FALTA_INFORMACAO = re.compile(r"não (trazem|traz|informa|informam|consta|constam|há informação|tem informação|"
                              r"encontrei)|sem informação", re.IGNORECASE)


def recusa_disfarcada(par: dict) -> bool:
    """Par marcado como respondido cuja primeira frase já diz que a informação não consta."""
    primeira = re.split(r"(?<=[.!?])\s+", par["resposta"].strip(), maxsplit=1)[0]
    return par["responde"] and bool(FALTA_INFORMACAO.search(primeira))


def preparar_pares(pares: list[dict], fora: set[str]) -> tuple[list[dict], int]:
    """Tira os reprovados na revisão e marca as recusas disfarçadas como recusa."""
    prontos, n_recusas = [], 0
    for p in pares:
        if p["id"] in fora:
            continue
        if recusa_disfarcada(p):
            p, n_recusas = {**p, "responde": False}, n_recusas + 1
        prontos.append(p)
    return prontos, n_recusas


def com_ruido(pares: list[dict], fracao: float = FRACAO_RUIDO, semente: int = config.SEMENTE) -> tuple[list[dict], int]:
    """Troca a pergunta de uma fração dos pares pela versão com erros de ortografia. A escolha depende só do id
    do par (é estável), e o negativo derivado de um par segue a mesma escolha, com a mesma pergunta."""
    saida, n = [], 0
    for p in pares:
        base = re.sub(r"(-(neg|dif|rev))+$", "", p["id"])
        resumo = hashlib.sha256(f"{semente}:ruido:{base}".encode()).digest()
        if int.from_bytes(resumo[:8], "big") / 2 ** 64 < fracao:
            p, n = {**p, "pergunta": ruido(p["pergunta"], semente=f"{semente}-{base}")}, n + 1
        saida.append(p)
    return saida, n


def salvar_epoca(modelo, epoca: float, passo: int, max_passos: int, saida: str) -> Path | None:
    """Guarda o adaptador do fim de cada época, menos a última (essa é o adaptador final, em `saida`).
    Serve para comparar, na validação, o adaptador de cada época sem treinar de novo."""
    if passo >= max_passos:
        return None
    pasta = Path(saida) / f"epoca-{round(epoca)}"
    modelo.save_pretrained(str(pasta))
    print(f"Adaptador do fim da época {round(epoca)} salvo em {pasta}")
    return pasta


def perda_por_epoca(historico: list[dict]) -> dict[int, float]:
    """Média das perdas de treino registradas (a cada 10 passos) em cada época, a partir do histórico.
    Substitui o `training_loss` do Trainer, que sai baixo demais num treino retomado: soma só os passos
    feitos depois da retomada e divide pelo total de passos."""
    perdas = defaultdict(list)
    for registro in historico:
        if "loss" in registro and "epoch" in registro:
            perdas[max(1, math.ceil(registro["epoch"]))].append(registro["loss"])
    return {epoca: sum(v) / len(v) for epoca, v in sorted(perdas.items())}


def ids_validacao_original(ids: list[str], fracao: float = 0.05, semente: int = config.SEMENTE) -> set[str]:
    """Os pares que o primeiro treino (08/12/2026) separou para validação, pelo mesmo sorteio do
    `train_test_split` (depende só do número de exemplos e da semente). Ficam fora de todo treino seguinte,
    para a perda de validação e a medição das recusas serem comparáveis."""
    from datasets import Dataset

    return set(Dataset.from_list([{"id": i} for i in ids]).train_test_split(test_size=fracao, seed=semente)["test"]["id"])


def reprovados(caminho: Path = REVISAO) -> set[str]:
    """Ids dos pares marcados com "n" na revisão humana."""
    if not caminho.exists():
        return set()
    with caminho.open(encoding="utf-8-sig", newline="") as f:
        return {linha["id"] for linha in csv.DictReader(f, delimiter=";")
                if (linha.get("aprovado (s/n)") or "").strip().lower().startswith("n")}


def montar_exemplos(pares: list[dict], trechos: list[dict], semente: int = config.SEMENTE,
                    entrega: str = config.ENTREGA, k_servicos: int = config.K_FICHAS) -> list[dict]:
    por_servico = defaultdict(list)
    for t in trechos:
        por_servico[t["servico_id"]].append(t)
    rng = random.Random(semente)
    servicos = sorted(por_servico)
    orgao = {t["servico_id"]: t.get("orgao_sigla") for t in trechos}
    bm25 = BM25(trechos)
    posicao = {t["trecho_id"]: i for i, t in enumerate(trechos)}
    instrucoes = instrucoes_locais(f"{PERSONA}\n\n{REGRAS_RAG}", ESQUEMA_RAG)  # as mesmas do LocalLLM na C4
    instrucoes_rev = instrucoes_locais(instrucoes_revisao(), ESQUEMA_RAG)  # as da revisão da CoVe

    def bloco(sid: str, notas: list[float] | None) -> list[dict]:
        if entrega == "fichas":
            return [ficha_inteira(por_servico[sid])]
        return [max(por_servico[sid], key=lambda t: notas[posicao[t["trecho_id"]]])]

    exemplos = []
    for p in pares:
        dono = p["servico_id"]  # o serviço cujo texto está no contexto
        if p.get("fichas"):  # recusa difícil (negativos_dificeis): as fichas vizinhas que a busca trouxe
            dono, *outros = p["fichas"]
        elif p["responde"]:
            outros = [s for s, _, _ in bm25.buscar_servicos(p["pergunta"], k=k_servicos + 1) if s != dono]
        else:
            da_pergunta = p.get("servico_da_pergunta", dono)
            alheios = [s for s in servicos if orgao[s] != orgao.get(da_pergunta)]
            dono, *outros = rng.sample(alheios, min(k_servicos, len(alheios)))
        contexto = [ficha_inteira(por_servico[dono])] if entrega == "fichas" else list(por_servico[dono])
        revisao = p.get("rascunho") is not None  # exemplo da revisão da CoVe (exemplos_revisao)
        # Na revisão, o rascunho e a lista de problemas ocupam parte do orçamento do contexto.
        tamanho = sum(len(t["texto"]) for t in contexto) + (
            len(entrada_revisao(p["pergunta"], [], p["rascunho"], p["problemas"])) if revisao else 0)
        notas = bm25.pontuar(p["pergunta"]) if entrega != "fichas" else None
        for sid in outros[: k_servicos - 1]:
            extra = bloco(sid, notas)
            if tamanho + sum(len(t["texto"]) for t in extra) <= ORCAMENTO_CONTEXTO:
                contexto += extra
                tamanho += sum(len(t["texto"]) for t in extra)
        rng.shuffle(contexto)
        saida = {"resposta": p["resposta"], "responde": p["responde"],
                 "servicos_usados": [p["servico_id"]] if p["responde"] else []}
        if revisao:
            sistema, usuario = instrucoes_rev, entrada_revisao(p["pergunta"], contexto, p["rascunho"], p["problemas"])
        else:
            sistema, usuario = instrucoes, (f"Trechos das Cartas de Serviços:\n\n{formatar_trechos(contexto)}"
                                            f"\n\nPergunta do cidadão:\n{p['pergunta']}")
        exemplos.append({
            "prompt": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
            "completion": [{"role": "assistant", "content": json.dumps(saida, ensure_ascii=False)}],
        })
    return exemplos


def main() -> None:
    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from transformers import TrainerCallback
    from trl import SFTConfig, SFTTrainer

    from cidadaogpt.avaliacao.metricas import ler_jsonl
    from cidadaogpt.llm import atencao_sem_gqa_sem_flash
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    atencao_sem_gqa_sem_flash()

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--modelo", default=config.MODELO_ABERTO)
    parser.add_argument("--epocas", type=float, default=2)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--max-exemplos", type=int, default=None)
    parser.add_argument("--max-passos", type=int, default=-1, help="para teste rápido")
    parser.add_argument("--saida", default=None,
                        help=f"padrão: {config.ADAPTADOR_QLORA}, {ADAPTADOR_DIFICEIS} com --dificeis "
                             f"ou {ADAPTADOR_REVISAO} com --revisao")
    parser.add_argument("--pares", type=Path, default=PARES)
    parser.add_argument("--dificeis", action="store_true",
                        help="acrescenta as recusas difíceis aprovadas (negativos_dificeis) e separa a validação "
                             "pelos mesmos pares do primeiro treino")
    parser.add_argument("--revisao", action="store_true",
                        help="acrescenta os exemplos da revisão da CoVe (exemplos_revisao) e separa a validação "
                             "pelos mesmos pares do primeiro treino")
    parser.add_argument("--retomar", action="store_true",
                        help="continua do último ponto de salvamento em --saida, com os mesmos argumentos")
    args = parser.parse_args()
    if args.saida is None:
        args.saida = str(ADAPTADOR_REVISAO if args.revisao else ADAPTADOR_DIFICEIS if args.dificeis
                         else config.ADAPTADOR_QLORA)
    retomar_de = None
    if args.retomar:
        from transformers.trainer_utils import get_last_checkpoint

        retomar_de = get_last_checkpoint(args.saida) if Path(args.saida).is_dir() else None
        if retomar_de is None:
            raise SystemExit(f"Nenhum ponto de salvamento em {args.saida}; rode sem --retomar")
        print(f"Retomando de {retomar_de}")

    pares = ler_jsonl(args.pares)
    if not pares:
        raise SystemExit(f"Sem pares em {args.pares}; rode python -m cidadaogpt.ajuste.gerar_pares")
    fora = reprovados()
    pares, n_recusas = preparar_pares(pares, fora)
    validacao = ids_validacao_original([p["id"] for p in pares])
    n_dificeis = 0
    if args.dificeis:
        from cidadaogpt.ajuste.negativos_dificeis import negativos_aprovados

        # No fim da lista: os sorteios dos exemplos originais (contexto dos negativos, ordem) não mudam.
        dificeis = negativos_aprovados("treino")
        if not dificeis:
            raise SystemExit("Nenhuma recusa difícil aprovada: rode antes cidadaogpt.ajuste.negativos_dificeis")
        pares, n_dificeis = pares + dificeis, len(dificeis)
    n_revisao = 0
    if args.revisao:
        from cidadaogpt.ajuste.exemplos_revisao import exemplos_salvos

        revisoes = exemplos_salvos()  # também no fim da lista, pelo mesmo motivo
        if not revisoes:
            raise SystemExit("Nenhum exemplo de revisão: rode antes cidadaogpt.ajuste.exemplos_revisao")
        pares, n_revisao = pares + revisoes, len(revisoes)
    pares, n_ruido = com_ruido(pares)
    print(f"{len(pares)} pares; {len(fora)} reprovados na revisão humana ficaram de fora; "
          f"{n_recusas} recusas disfarçadas passaram a contar como recusa; {n_ruido} perguntas com ruído; "
          f"{n_dificeis} recusas difíceis; {n_revisao} exemplos de revisão")
    exemplos = montar_exemplos(pares, gerar_trechos(carregar_servicos(config.snapshot())))
    if args.max_exemplos:
        exemplos = exemplos[:args.max_exemplos]
    if args.dificeis or args.revisao:
        from datasets import DatasetDict

        dados = DatasetDict(
            train=Dataset.from_list([e for p, e in zip(pares, exemplos) if p["id"] not in validacao]),
            test=Dataset.from_list([e for p, e in zip(pares, exemplos) if p["id"] in validacao]))
    else:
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
        save_strategy="steps", save_steps=SALVAR_A_CADA, save_total_limit=2, bf16=True, gradient_checkpointing=True, max_length=MAX_TOKENS,
        completion_only_loss=True, report_to=[], seed=config.SEMENTE,
    )
    trainer = SFTTrainer(model=modelo, args=treino, train_dataset=dados["train"], eval_dataset=dados["test"],
                         processing_class=tokenizer, peft_config=lora)

    class SalvarEpoca(TrainerCallback):
        def on_epoch_end(self, _args, state, control, model=None, **kwargs):
            salvar_epoca(model, state.epoch, state.global_step, state.max_steps, args.saida)

    trainer.add_callback(SalvarEpoca())
    inicio = dt.datetime.now()
    trainer.train(resume_from_checkpoint=retomar_de)
    trainer.save_model(args.saida)
    tokenizer.save_pretrained(args.saida)
    avaliacao = trainer.evaluate()
    info = {"modelo_base": args.modelo, "reprovados_na_revisao": sorted(fora),
            "recusas_disfarcadas": n_recusas, "perguntas_com_ruido": n_ruido, "recusas_dificeis": n_dificeis, "exemplos_revisao": n_revisao, "n_treino": len(dados["train"]), "n_validacao": len(dados["test"]),
            "entrega": config.ENTREGA, "orcamento_contexto": ORCAMENTO_CONTEXTO, "max_tokens": MAX_TOKENS,
            "epocas": args.epocas, "max_passos": args.max_passos, "max_exemplos": args.max_exemplos,
            "retomado_de": retomar_de,
            "lr": args.lr, "rank": args.rank, "alpha": 2 * args.rank,
            "inicio": inicio.isoformat(timespec="seconds"), "fim": dt.datetime.now().isoformat(timespec="seconds"),
            "perda_treino_por_epoca": perda_por_epoca(trainer.state.log_history), "perda_validacao": avaliacao.get("eval_loss"),
            "historico": trainer.state.log_history}
    with open(f"{args.saida}/treino.json", "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    print(f"Adaptador salvo em {args.saida} (perda de validação {avaliacao.get('eval_loss')})")


if __name__ == "__main__":
    main()
