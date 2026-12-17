"""Mede as recusas indevidas do modelo aberto na validação, antes de escolher a época do QLoRA.

Critério fixado em 08/12/2026, antes do resultado:
- recusa indevida = pergunta com resposta nas Cartas, com a ficha certa entregue ao gerador, que o modelo recusa
  (recusar sem a ficha certa é acerto);
- acima de 10%, olhar os casos antes de mudar algo;
- fica a época com menos recusas indevidas, desde que continue recusando as perguntas sem resposta.

A medição não usa a API: busca só pelo embedding, sem reescrita, e só o rascunho do gerador (sem CoVe). A busca e
a montagem das fichas são as do `pipeline.Assistente` (entrega "fichas"); o rascunho é a mesma chamada
`gerar_com_trechos` que a C4-base e a C4 fazem no pipeline.

Para caber na GPU de 12 GB, roda em duas fases no mesmo processo: primeiro a busca de todas as perguntas (gravada
em `fichas.json`), depois o modelo de embedding sai da memória e entra o modelo local, uma versão por vez.
As respostas vão para `respostas.jsonl`; uma nova chamada pula o que já foi feito.

Com `--conjunto pares`, mede nos 64 pares respondidos que nenhum treino viu (a validação do primeiro treino) e nas
recusas difíceis montadas a partir deles (negativos_dificeis), com as fichas vizinhas fixadas.

Uso:
    python -m cidadaogpt.ajuste.medir_recusas                       # todas as versões já treinadas
    python -m cidadaogpt.ajuste.medir_recusas --conjunto pares
    python -m cidadaogpt.ajuste.medir_recusas --versoes base epoca-1 --limite 3
    python -m cidadaogpt.ajuste.medir_recusas --resumo              # só recalcula a tabela
"""

from __future__ import annotations

import argparse
import datetime as dt
import gc
import json
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.avaliacao.metricas import ler_jsonl

PASTAS = {"validacao": config.DIR_RESULTADOS / "validacao-c4-recusas",
          "pares": config.DIR_RESULTADOS / "pares-guardados-c4-recusas"}
_DIFICEIS = config.DIR_MODELOS / "qlora-dificeis"
_REVISAO = config.DIR_MODELOS / "qlora-revisao"
VERSOES = {"base": None, "epoca-1": config.ADAPTADOR_QLORA / "epoca-1", "epoca-2": config.ADAPTADOR_QLORA,
           "dificeis-1": _DIFICEIS / "epoca-1", "dificeis-2": _DIFICEIS,
           "revisao-1": _REVISAO / "epoca-1", "revisao-2": _REVISAO}
LIMITE_RECUSA_INDEVIDA = 0.10


def classificar(pergunta: dict, ids_entregues: list[str], responde: bool | None) -> str:
    """Situação de uma resposta para o critério. `responde` None = saída sem JSON válido."""
    if responde is None:
        return "erro"
    if not pergunta["tem_resposta"]:
        return "sem resposta: recusou" if not responde else "sem resposta: respondeu"
    if not set(pergunta["servicos"]) & set(ids_entregues):
        return "sem a ficha certa: recusou" if not responde else "sem a ficha certa: respondeu"
    return "com a ficha certa: respondeu" if responde else "com a ficha certa: recusou"


def resumir(registros: list[dict]) -> dict[str, dict]:
    resumo = {}
    for versao in VERSOES:
        regs = [r for r in registros if r["versao"] == versao]
        if not regs:
            continue
        cont: dict[str, int] = {}
        for r in regs:
            cont[r["situacao"]] = cont.get(r["situacao"], 0) + 1
        com_ficha = cont.get("com a ficha certa: respondeu", 0) + cont.get("com a ficha certa: recusou", 0)
        sem_resp = cont.get("sem resposta: recusou", 0) + cont.get("sem resposta: respondeu", 0)
        resumo[versao] = {
            "n": len(regs), "contagem": dict(sorted(cont.items())),
            "recusa_indevida": cont.get("com a ficha certa: recusou", 0) / com_ficha if com_ficha else None,
            "recusa_sem_resposta": cont.get("sem resposta: recusou", 0) / sem_resp if sem_resp else None,
            "erros": cont.get("erro", 0),
        }
    return resumo


def imprimir(resumo: dict[str, dict]) -> None:
    print("\nVersão     n   recusa indevida (com a ficha certa)   recusa nas sem resposta   erros")
    for versao, r in resumo.items():
        c = r["contagem"]
        com = c.get("com a ficha certa: recusou", 0), c.get("com a ficha certa: respondeu", 0) + c.get(
            "com a ficha certa: recusou", 0)
        sem = c.get("sem resposta: recusou", 0), c.get("sem resposta: recusou", 0) + c.get("sem resposta: respondeu", 0)
        ri = f"{com[0]}/{com[1]} = {r['recusa_indevida']:.0%}" if r["recusa_indevida"] is not None else "-"
        rs = f"{sem[0]}/{sem[1]} = {r['recusa_sem_resposta']:.0%}" if r["recusa_sem_resposta"] is not None else "-"
        alerta = "  <- acima de 10%" if (r["recusa_indevida"] or 0) > LIMITE_RECUSA_INDEVIDA else ""
        print(f"{versao:<9} {r['n']:>3}   {ri:<35} {rs:<25} {r['erros']}{alerta}")
    print("\nContagem por situação:")
    for versao, r in resumo.items():
        print(f"  {versao}: " + "; ".join(f"{k}: {v}" for k, v in r["contagem"].items()))


def buscar_fichas(perguntas: list[dict], arquivo: Path) -> dict[str, dict]:
    """Fase 1: a busca do pipeline (só embedding, sem reescrita) para todas as perguntas; grava e libera a GPU."""
    if arquivo.exists():
        gravado = json.loads(arquivo.read_text(encoding="utf-8"))
        if all(p["id"] in gravado for p in perguntas):
            return gravado
    from cidadaogpt.filtro import filtrar
    from cidadaogpt.pipeline import Assistente

    assistente = Assistente()
    buscador = assistente.buscador
    saida = {}
    for p in perguntas:
        q = filtrar(p["pergunta"]).texto
        if p.get("fichas"):  # recusa difícil: as fichas vizinhas, fixadas quando o exemplo foi montado
            saida[p["id"]] = {"pergunta_mascarada": q, "ids": p["fichas"], "conf_recuperacao": None}
            continue
        recuperados = buscador.buscar_trechos([q], k=max(config.K_TRECHOS, 30))
        ids = list(dict.fromkeys(r.trecho["servico_id"] for r in recuperados))[:config.K_FICHAS]
        saida[p["id"]] = {"pergunta_mascarada": q, "ids": ids,
                          "conf_recuperacao": buscador.confianca(recuperados[:config.K_TRECHOS])}
    arquivo.write_text(json.dumps({"busca": buscador.descricao, **saida}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
    del assistente, buscador
    liberar_gpu()
    return json.loads(arquivo.read_text(encoding="utf-8"))


def perguntas_dos_pares_guardados() -> list[dict]:
    """Os 64 pares respondidos que o primeiro treino separou para validação (nenhum treino os viu) e as recusas
    difíceis montadas a partir deles, com a mesma troca por ruído do treino."""
    from cidadaogpt.ajuste.negativos_dificeis import negativos_aprovados, pares_preparados
    from cidadaogpt.ajuste.treinar_qlora import com_ruido

    pares, validacao = pares_preparados()
    itens = [p for p in pares if p["id"] in validacao and p["responde"]] + negativos_aprovados("validacao")
    itens, _ = com_ruido(itens)
    return [{"id": p["id"], "pergunta": p["pergunta"], "estrato": None, "tem_resposta": p["responde"],
             "servicos": [p["servico_id"]] if p["responde"] else [], "fichas": p.get("fichas")} for p in itens]


def liberar_gpu() -> None:
    import torch

    from cidadaogpt import densa

    densa.carregar_modelo.cache_clear()
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--versoes", nargs="+", choices=list(VERSOES),
                        help="padrão: todas as que já têm adaptador treinado")
    parser.add_argument("--conjunto", choices=list(PASTAS), default="validacao",
                        help="validacao: as 72 perguntas; pares: os pares guardados do treino e suas recusas difíceis")
    parser.add_argument("--limite", type=int, default=None, help="só as N primeiras perguntas")
    parser.add_argument("--resumo", action="store_true", help="só recalcula a tabela a partir das respostas")
    args = parser.parse_args()
    if not args.versoes:
        args.versoes = [v for v, a in VERSOES.items() if a is None or (a / "adapter_config.json").exists()]

    pasta = PASTAS[args.conjunto]
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "respostas.jsonl"
    if args.resumo:
        resumo = resumir(ler_jsonl(arquivo))
        imprimir(resumo)
        (pasta / "resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")
        return

    if args.conjunto == "validacao":
        perguntas = [p for p in ler_jsonl(config.PERGUNTAS) if p.get("particao") == "validacao"]
    else:
        perguntas = perguntas_dos_pares_guardados()
    if args.limite:
        perguntas = perguntas[:args.limite]
    busca = buscar_fichas(perguntas, pasta / "fichas.json")
    print(f"{len(perguntas)} perguntas; busca: {busca['busca']}")

    from cidadaogpt.geracao import gerar_com_trechos
    from cidadaogpt.llm import LocalLLM
    from cidadaogpt.pipeline import versao_codigo
    from cidadaogpt.trechos import carregar_servicos, fichas, gerar_trechos

    todos = gerar_trechos(carregar_servicos(config.snapshot()))
    feitos = {(r["versao"], r["pergunta_id"]) for r in ler_jsonl(arquivo) if r["situacao"] != "erro"}
    with arquivo.open("a", encoding="utf-8") as saida:
        for versao in args.versoes:
            pendentes = [p for p in perguntas if (versao, p["id"]) not in feitos]
            if not pendentes:
                continue
            adaptador = VERSOES[versao]
            if adaptador is not None and not (adaptador / "adapter_config.json").exists():
                raise FileNotFoundError(f"Adaptador não encontrado em {adaptador}")
            llm = LocalLLM(config.MODELO_ABERTO, adaptador=adaptador)
            for i, p in enumerate(pendentes, 1):
                b = busca[p["id"]]
                trechos = fichas(b["ids"], todos)
                reg = {"data": dt.datetime.now().isoformat(timespec="seconds"), "versao": versao,
                       "pergunta_id": p["id"], "estrato": p.get("estrato"), "tem_resposta": p["tem_resposta"],
                       "servicos_gabarito": p["servicos"], "ids_entregues": b["ids"],
                       "conf_recuperacao": b["conf_recuperacao"], "versao_codigo": versao_codigo(),
                       "snapshot": config.snapshot().name}
                try:
                    g = gerar_com_trechos(llm, b["pergunta_mascarada"], trechos)
                    reg.update(responde=g.responde, resposta=g.resposta, servicos_usados=g.servicos_usados,
                               chamada=g.saida.resumo(), erro=None)
                except Exception as erro:  # JSON inválido etc.: registra e segue
                    reg.update(responde=None, resposta=None, servicos_usados=[], chamada=None,
                               erro=f"{type(erro).__name__}: {erro}")
                reg["situacao"] = classificar(p, b["ids"], reg["responde"])
                saida.write(json.dumps(reg, ensure_ascii=False) + "\n")
                saida.flush()
                lat = reg["chamada"]["latencia_s"] if reg["chamada"] else 0
                print(f"[{versao} {i}/{len(pendentes)}] {p['id']}: {reg['situacao']} ({lat:.1f}s)", flush=True)
            del llm
            liberar_gpu()

    resumo = resumir(ler_jsonl(arquivo))
    imprimir(resumo)
    (pasta / "resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
