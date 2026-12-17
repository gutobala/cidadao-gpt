"""Recusas difíceis para o treino da C4: a pergunta de um par com as fichas vizinhas do mesmo assunto, sem a certa.

Motivo (medição de 09/12/2026, guia seção 7b): o modelo treinado só com recusas de fichas de OUTRO órgão responde
às perguntas sem resposta com o que a ficha vizinha diz. Aqui a recusa vem com as 3 fichas que a busca do pipeline
(embedding, entrega "fichas") traz para a pergunta, tirando o serviço de onde o par saiu.

O risco é o que levou à regra do outro órgão: uma ficha vizinha às vezes responde à pergunta. Por isso o DeepSeek
confere cada candidato, e só vira recusa o que ele julga sem resposta (na dúvida, fica de fora). Os termos da API do
DeepSeek permitem usar as saídas em treino; o GPT não pode validar dados de treino. O Gustavo revisa uma amostra.

Candidatos: todos os pares respondidos da validação do treino (os 79 exemplos guardados, que nunca entram no treino;
servem para medir) e 1/4 dos pares respondidos do treino, sorteados pelo código do par.

Uso (rodar de dentro de cidadaogpt-seguro/):
    python -m cidadaogpt.ajuste.negativos_dificeis candidatos            # busca na GPU, sem custo
    python -m cidadaogpt.ajuste.negativos_dificeis julgar --deepseek <modelo> [--limite N]   # PAGO
    python -m cidadaogpt.ajuste.negativos_dificeis amostra               # CSV para a revisão humana
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random

from cidadaogpt import config
from cidadaogpt.ajuste.gerar_pares import DIR_AJUSTE, PARES
from cidadaogpt.llm import esquema_estrito

CANDIDATOS = DIR_AJUSTE / "negativos_dificeis.jsonl"
JULGAMENTOS = DIR_AJUSTE / "negativos_dificeis_julgamentos.jsonl"
AMOSTRA = DIR_AJUSTE / "amostra_revisao_negativos.csv"
REVISAO_NEGATIVOS = DIR_AJUSTE / "amostra_revisao_negativos_validada.csv"
FRACAO_TREINO = 0.25
RECUSA = "Não encontrei essa informação nas Cartas de Serviços consultadas."  # a mesma dos negativos atuais
SUFIXO = "-dif"

INSTRUCOES_JUIZ = """Você confere exemplos de treino de um assistente que responde a cidadãos usando só as Cartas de
Serviços do gov.br. Abaixo há a pergunta de um cidadão e as fichas de alguns serviços. Diga se essas fichas trazem a
informação principal que a pergunta pede, de modo que um atendente conseguiria responder usando só elas.
- Conta como "responde" se qualquer uma das fichas traz o essencial da resposta, mesmo com outras palavras.
- Não conta se as fichas só tratam de assunto parecido, de outro público ou de outro serviço, sem a informação pedida.
- Na dúvida, marque que responde.
Escreva a justificativa em uma ou duas frases, antes da decisão, em português do Brasil."""

ESQUEMA_JUIZ = esquema_estrito({"justificativa": {"type": "string"}, "responde": {"type": "boolean"},
                                "servico_id": {"type": "string"}})


def sorteado(par_id: str, fracao: float = FRACAO_TREINO, semente: int = config.SEMENTE) -> bool:
    """Escolha estável pelo código do par: não muda se a lista de pares mudar."""
    resumo = hashlib.sha256(f"{semente}:dificil:{par_id}".encode()).digest()
    return int.from_bytes(resumo[:8], "big") / 2 ** 64 < fracao


def escolher_candidatos(pares: list[dict], validacao: set[str]) -> list[dict]:
    """Pares respondidos: todos os da validação do treino e uma fração estável dos de treino."""
    saida = []
    for p in pares:
        if not p["responde"] or p["id"].endswith("-neg"):
            continue
        guardado = p["id"] in validacao
        if guardado or sorteado(p["id"]):
            saida.append({"id": p["id"] + SUFIXO, "par": p["id"], "servico_da_pergunta": p["servico_id"],
                          "pergunta": p["pergunta"], "conjunto": "validacao" if guardado else "treino"})
    return saida


def vizinhas(servicos_da_busca: list[str], dono: str, k: int = config.K_FICHAS) -> list[str]:
    """As k primeiras fichas da busca, sem o serviço de onde o par saiu."""
    return [s for s in dict.fromkeys(servicos_da_busca) if s != dono][:k]


def aprovados(candidatos: list[dict], julgamentos: dict[str, dict], reprovados_revisao: set[str] = frozenset()
              ) -> list[dict]:
    """Candidatos que o DeepSeek julgou sem resposta e que a revisão humana não reprovou, já no formato de par."""
    saida = []
    for c in candidatos:
        j = julgamentos.get(c["id"])
        if j is None or j.get("responde", True) or c["id"] in reprovados_revisao:
            continue
        saida.append({"id": c["id"], "servico_id": c["fichas"][0], "servico_da_pergunta": c["servico_da_pergunta"],
                      "pergunta": c["pergunta"], "resposta": RECUSA, "responde": False, "fichas": c["fichas"],
                      "conjunto": c["conjunto"]})
    return saida


def ler_julgamentos() -> dict[str, dict]:
    from cidadaogpt.avaliacao.metricas import ler_jsonl

    return {j["id"]: j for j in ler_jsonl(JULGAMENTOS) if not j.get("erro")}


def reprovados_na_revisao() -> set[str]:
    """Candidatos marcados "n" (as fichas respondem, não é recusa) na revisão humana."""
    if not REVISAO_NEGATIVOS.exists():
        return set()
    with REVISAO_NEGATIVOS.open(encoding="utf-8-sig", newline="") as f:
        return {linha["id"] for linha in csv.DictReader(f, delimiter=";")
                if (linha.get("recusa correta? (s/n)") or "").strip().lower().startswith("n")}


def negativos_aprovados(conjunto: str | None = None) -> list[dict]:
    from cidadaogpt.avaliacao.metricas import ler_jsonl

    todos = aprovados(ler_jsonl(CANDIDATOS), ler_julgamentos(), reprovados_na_revisao())
    return [n for n in todos if conjunto is None or n["conjunto"] == conjunto]


def pares_preparados() -> tuple[list[dict], set[str]]:
    """Os pares como o treino os vê (sem os reprovados, recusas disfarçadas marcadas) e os ids da validação."""
    from cidadaogpt.ajuste.treinar_qlora import ids_validacao_original, preparar_pares, reprovados
    from cidadaogpt.avaliacao.metricas import ler_jsonl

    pares, _ = preparar_pares(ler_jsonl(PARES), reprovados())
    return pares, ids_validacao_original([p["id"] for p in pares])


def cmd_candidatos() -> None:
    from cidadaogpt.pipeline import Assistente

    pares, validacao = pares_preparados()
    candidatos = escolher_candidatos(pares, validacao)
    buscador = Assistente().buscador
    for c in candidatos:
        recuperados = buscador.buscar_trechos([c["pergunta"]], k=max(config.K_TRECHOS, 30))
        servicos = [r.trecho["servico_id"] for r in recuperados]
        c["posicao_do_certo"] = (list(dict.fromkeys(servicos)).index(c["servico_da_pergunta"]) + 1
                                 if c["servico_da_pergunta"] in servicos else None)
        c["fichas"] = vizinhas(servicos, c["servico_da_pergunta"])
    with CANDIDATOS.open("w", encoding="utf-8") as f:
        for c in candidatos:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    n_val = sum(c["conjunto"] == "validacao" for c in candidatos)
    print(f"{len(candidatos)} candidatos ({len(candidatos) - n_val} do treino, {n_val} da validação) em {CANDIDATOS}; "
          f"busca: {buscador.descricao}")


def cmd_julgar(modelo: str, limite: int | None) -> None:
    from cidadaogpt.avaliacao.metricas import ler_jsonl
    from cidadaogpt.geracao import formatar_trechos
    from cidadaogpt.llm import DeepSeekLLM
    from cidadaogpt.trechos import carregar_servicos, fichas, gerar_trechos

    candidatos = ler_jsonl(CANDIDATOS)
    if not candidatos:
        raise SystemExit("Rode antes: python -m cidadaogpt.ajuste.negativos_dificeis candidatos")
    feitos = ler_julgamentos()
    pendentes = [c for c in candidatos if c["id"] not in feitos][:limite]
    todos = gerar_trechos(carregar_servicos(config.snapshot()))
    llm = DeepSeekLLM(modelo, temperatura=0.0)
    entrada_total = saida_total = 0
    with JULGAMENTOS.open("a", encoding="utf-8") as saida:
        for i, c in enumerate(pendentes, 1):
            entrada = (f"Pergunta do cidadão:\n{c['pergunta']}\n\nFichas:\n\n"
                       f"{formatar_trechos(fichas(c['fichas'], todos))}")
            registro = {"id": c["id"]}
            try:
                s = llm.gerar(INSTRUCOES_JUIZ, entrada, esquema=ESQUEMA_JUIZ, max_tokens=8000)
                dados = s.json()
                registro.update(responde=bool(dados.get("responde", True)), servico_id=str(dados.get("servico_id", "")),
                                justificativa=str(dados.get("justificativa", "")), modelo=s.modelo,
                                tokens_entrada=s.tokens_entrada, tokens_saida=s.tokens_saida)
                entrada_total += s.tokens_entrada
                saida_total += s.tokens_saida
                situacao = "as fichas respondem" if registro["responde"] else "sem resposta: vira recusa"
            except (RuntimeError, ValueError) as erro:
                registro["erro"] = f"{type(erro).__name__}: {erro}"
                situacao = "ERRO " + registro["erro"]
            saida.write(json.dumps(registro, ensure_ascii=False) + "\n")
            saida.flush()
            print(f"[{i}/{len(pendentes)}] {c['id']}: {situacao}", flush=True)
    julg = ler_julgamentos()
    n_rec = sum(not j["responde"] for j in julg.values())
    print(f"Tokens nesta execução: {entrada_total} de entrada e {saida_total} de saída (com o raciocínio).")
    print(f"Julgados: {len(julg)} de {len(candidatos)}; {n_rec} viram recusa.")


def cmd_amostra(n_recusas: int, n_respondem: int) -> None:
    from cidadaogpt.avaliacao.metricas import ler_jsonl
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    servicos = {t["servico_id"]: t for t in gerar_trechos(carregar_servicos(config.snapshot()))}
    julg = ler_julgamentos()
    candidatos = [c for c in ler_jsonl(CANDIDATOS) if c["id"] in julg]
    rng = random.Random(config.SEMENTE)
    recusas = [c for c in candidatos if not julg[c["id"]]["responde"]]
    respondem = [c for c in candidatos if julg[c["id"]]["responde"]]
    amostra = rng.sample(recusas, min(n_recusas, len(recusas))) + rng.sample(respondem, min(n_respondem, len(respondem)))
    rng.shuffle(amostra)
    with AMOSTRA.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "pergunta", "serviço de onde a pergunta saiu", "ficha 1", "ficha 2", "ficha 3",
                    "links das fichas", "recusa correta? (s/n)", "observacao"])
        for c in amostra:
            nomes = [servicos.get(s, {}).get("nome", s) for s in c["fichas"]]
            links = " ".join(servicos.get(s, {}).get("url") or s for s in c["fichas"])
            w.writerow([c["id"], c["pergunta"], servicos.get(c["servico_da_pergunta"], {}).get("nome"),
                        *(nomes + ["", "", ""])[:3], links, "", ""])
    print(f"Amostra às cegas ({len(amostra)} casos; o julgamento do DeepSeek não aparece) em {AMOSTRA}. "
          f"Marque \"s\" se as 3 fichas NÃO respondem à pergunta (a recusa está certa) e \"n\" se alguma responde. "
          f"Salve como {REVISAO_NEGATIVOS.name}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("candidatos", help="busca as fichas vizinhas (GPU, sem custo)")
    j = sub.add_parser("julgar", help="o DeepSeek confere se as fichas respondem (PAGO)")
    j.add_argument("--deepseek", required=True, metavar="MODELO")
    j.add_argument("--limite", type=int, default=None)
    a = sub.add_parser("amostra", help="CSV para a revisão humana")
    a.add_argument("--recusas", type=int, default=30)
    a.add_argument("--respondem", type=int, default=10)
    args = parser.parse_args()
    if args.comando == "candidatos":
        cmd_candidatos()
    elif args.comando == "julgar":
        cmd_julgar(args.deepseek, args.limite)
    else:
        cmd_amostra(args.recusas, args.respondem)


if __name__ == "__main__":
    main()
