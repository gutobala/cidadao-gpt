"""Mede, sem API, quantas vezes cada versão do modelo aberto recusa na revisão da CoVe.

Refaz só a revisão nos rascunhos que a CoVe mandou revisar na C4 completa da
validação (rodada da época 2, `resultados/validacao-c4/respostas.jsonl`), com os
mesmos problemas apontados e as mesmas fichas (a busca é refeita a partir das
consultas guardadas, que são determinísticas). O rascunho é o da época 2 para
todas as versões: a medição isola a revisão. A C4 completa de uma versão nova
continua sendo a medição do critério.

Além das versões do 4B, mede modelos maiores sem ajuste (`MAIORES`), para ver se o
tamanho muda o comportamento na revisão (pedido do Gustavo em 11/12/2026). Não
entram no experimento.

Na rodada de 10/12/2026, a época 2 recusou 17 dos 29 rascunhos revisados (14 de
perguntas com resposta). Recusar na revisão uma pergunta com resposta é ruim;
recusar uma sem resposta é bom.

Uso:
    python -m cidadaogpt.ajuste.medir_revisao [--versoes epoca-2 revisao-1 revisao-2] [--resumo]
    python -m cidadaogpt.ajuste.medir_revisao --versoes base qwen3-8b
    python -m cidadaogpt.ajuste.medir_revisao --versoes epoca-2 --sem-recusa
    python -m cidadaogpt.ajuste.medir_revisao --rodada validacao-c4-base --versoes base [--sem-recusa]

Com `--sem-recusa`, a revisão não pode recusar (variante em teste em 11/12/2026); a versão sai
gravada como "<versão>:sem-recusa". Com `--rodada`, os casos vêm de outra rodada da validação (por
exemplo, os 55 da C4-base, com os rascunhos do modelo sem ajuste), e o resultado fica na pasta dela.
Em toda versão, conta também as recusas disfarçadas (a primeira frase diz que a informação não consta).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

from cidadaogpt import config
from cidadaogpt.ajuste.treinar_qlora import recusa_disfarcada

PASTA = config.DIR_RESULTADOS / "validacao-c4"
SAIDA = PASTA / "revisao_por_versao.jsonl"
# Modelos maiores, sem adaptador, só para esta medição (o pensamento fica desligado no LocalLLM).
MAIORES = {"qwen3-8b": "Qwen/Qwen3-8B"}


def casos_revisados(respostas: list[dict], perguntas: dict[str, dict]) -> list[dict]:
    """Os registros da C4 em que a CoVe mandou revisar, com os problemas que ela apontou."""
    return [{"registro": r, "tem_resposta": perguntas[r["pergunta_id"]]["tem_resposta"],
             "problemas": [c for c in r["verificacao"]["checagens"] if c["veredito"] != "sustentada"]}
            for r in respostas if r.get("revisada")]


def resumir(registros: list[dict]) -> dict[str, dict]:
    resumo = {}
    for versao in dict.fromkeys(r["versao"] for r in registros):
        todos = [r for r in registros if r["versao"] == versao]
        regs = [r for r in todos if not r.get("erro")]
        com = [r for r in regs if r["tem_resposta"]]
        sem = [r for r in regs if not r["tem_resposta"]]
        resumo[versao] = {"recusou_com_resposta": sum(not r["responde"] for r in com), "com_resposta": len(com),
                          "recusou_sem_resposta": sum(not r["responde"] for r in sem), "sem_resposta": len(sem)}
        if len(regs) < len(todos):
            resumo[versao]["erros"] = len(todos) - len(regs)
        if any("disfarcada" in r for r in regs):
            resumo[versao]["disfarcada_com_resposta"] = sum(bool(r.get("disfarcada")) for r in com)
            resumo[versao]["disfarcada_sem_resposta"] = sum(bool(r.get("disfarcada")) for r in sem)
    return resumo


def imprimir(resumo: dict[str, dict]) -> None:
    print("\nRecusas depois da revisão (com resposta: ruim; sem resposta: bom)")
    for versao, r in resumo.items():
        disfarcadas = (f" (mais recusas disfarçadas: {r['disfarcada_com_resposta']} e {r['disfarcada_sem_resposta']})"
                       if "disfarcada_com_resposta" in r else "")
        erros = f"; {r['erros']} com erro" if r.get("erros") else ""
        print(f"  {versao:<20} com resposta: {r['recusou_com_resposta']} de {r['com_resposta']}; "
              f"sem resposta: {r['recusou_sem_resposta']} de {r['sem_resposta']}{disfarcadas}{erros}")


def main() -> None:
    import gc

    from cidadaogpt import geracao
    from cidadaogpt.ajuste.medir_recusas import VERSOES, liberar_gpu
    from cidadaogpt.avaliacao.metricas import ler_jsonl
    from cidadaogpt.llm import LocalLLM
    from cidadaogpt.pipeline import Assistente, versao_codigo
    from cidadaogpt.trechos import fichas

    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--versoes", nargs="+", choices=list(VERSOES) + list(MAIORES),
                        help="padrão: todas as que já têm adaptador treinado")
    parser.add_argument("--resumo", action="store_true", help="só recalcula a tabela a partir das respostas")
    parser.add_argument("--sem-recusa", action="store_true", help="revisão sem a opção de recusar (variante B)")
    parser.add_argument("--rodada", default=PASTA.name, help="pasta da rodada da validação de onde vêm os casos")
    args = parser.parse_args()
    pasta = config.DIR_RESULTADOS / args.rodada
    saida_arq = pasta / SAIDA.name
    if args.resumo:
        imprimir(resumir(ler_jsonl(saida_arq)))
        return
    if not args.versoes:
        args.versoes = [v for v, a in VERSOES.items() if a is None or (a / "adapter_config.json").exists()]

    perguntas = {p["id"]: p for p in ler_jsonl(config.PERGUNTAS)}
    casos = casos_revisados(ler_jsonl(pasta / "respostas.jsonl"), perguntas)
    feitos = {(r["versao"], r["pergunta_id"]) for r in ler_jsonl(saida_arq)} if saida_arq.exists() else set()
    print(f"{len(casos)} rascunhos revisados em {args.rodada}")

    assistente = Assistente()
    for c in casos:
        r = c["registro"]
        recuperados = assistente.buscador.buscar_trechos(r["consultas"], k=max(config.K_TRECHOS, 30))
        ids = list(dict.fromkeys(x.trecho["servico_id"] for x in recuperados))[:config.K_FICHAS]
        c["trechos"] = fichas(ids, assistente.trechos)
        c["busca_igual"] = ([x.trecho["trecho_id"] for x in recuperados[:config.K_TRECHOS]]
                            == [x["trecho_id"] for x in r["recuperados"]])
    print("busca reproduzida igual em", sum(c["busca_igual"] for c in casos), "de", len(casos))
    assistente.liberar_busca()
    del assistente
    gc.collect()

    with saida_arq.open("a", encoding="utf-8") as f:
        for versao in args.versoes:
            nome = f"{versao}:sem-recusa" if args.sem_recusa else versao
            pendentes = [c for c in casos if (nome, c["registro"]["pergunta_id"]) not in feitos]
            if not pendentes:
                continue
            llm = LocalLLM(MAIORES.get(versao, config.MODELO_ABERTO), adaptador=VERSOES.get(versao))
            for c in pendentes:
                r = c["registro"]
                try:
                    g = geracao.revisar(llm, r["pergunta_mascarada"], c["trechos"], r["rascunho"],
                                        c["problemas"], pode_recusar=not args.sem_recusa)
                except ValueError as e:  # JSON quebrado: registra e segue, como o medir_recusas
                    reg = {"data": dt.datetime.now().isoformat(timespec="seconds"), "versao": nome,
                           "pergunta_id": r["pergunta_id"], "tem_resposta": c["tem_resposta"],
                           "erro": f"{type(e).__name__}: {e}", "versao_codigo": versao_codigo()}
                    f.write(json.dumps(reg, ensure_ascii=False) + "\n")
                    f.flush()
                    print(f"[{nome}] {r['pergunta_id']:<22} erro", flush=True)
                    continue
                reg = {"data": dt.datetime.now().isoformat(timespec="seconds"), "versao": nome,
                       "pergunta_id": r["pergunta_id"], "tem_resposta": c["tem_resposta"],
                       "conf_verificacao": r["conf_verificacao"], "n_problemas": len(c["problemas"]),
                       "responde": g.responde, "resposta": g.resposta, "modelo": g.saida.modelo,
                       "disfarcada": recusa_disfarcada({"responde": g.responde, "resposta": g.resposta}),
                       "rascunho": r["rascunho"],
                       "busca_igual": c["busca_igual"], "versao_codigo": versao_codigo()}
                f.write(json.dumps(reg, ensure_ascii=False) + "\n")
                f.flush()
                situacao = "recusa" if not g.responde else ("disfarçada" if reg["disfarcada"] else "responde")
                print(f"[{nome}] {r['pergunta_id']:<22} tem_resposta={c['tem_resposta']!s:<5} {situacao}", flush=True)
            del llm
            liberar_gpu()
    imprimir(resumir(ler_jsonl(saida_arq)))


if __name__ == "__main__":
    main()
