"""Exemplos da tarefa de revisão da CoVe para o treino da C4, montados só por código.

Na C4 completa da validação (10/12/2026), o modelo pequeno recusava na revisão da
CoVe (17 de 29 rascunhos revisados), mesmo quando só uma afirmação secundária
tinha problema: o primeiro treino não trazia nenhum exemplo dessa tarefa. Este
módulo monta exemplos dela a partir dos pares do DeepSeek, sem chamar nenhum
LLM (o GPT não pode gerar nem validar dados de treino). O formato da entrada é o
mesmo da revisão no pipeline (`geracao.entrada_revisao`).

Dois tipos:
- corrigir e manter: o rascunho é a resposta de um par respondido, com um
  problema colocado de propósito; a lista de problemas aponta esse problema, e o
  alvo é a resposta sem ele, com "responde" true. Os problemas são:
  - inserir: uma frase da resposta de outro serviço (de preferência do mesmo
    órgão), fora do contexto, que a verificação não encontra nos trechos; o
    alvo é a resposta original;
  - remover: uma frase secundária da resposta (nunca a primeira) que a
    verificação não confirmou; o alvo é a resposta sem essa frase.

  Havia um terceiro tipo, numero: um número da resposta trocado, que a
  verificação contradizia citando a frase original do par. A revisão humana da
  amostra (10/12/2026) reprovou 5 dos 6 exemplos com esse tipo: 2 porque a troca
  caía no número de um item de lista ("4) Digite" virando "8) Digite"), e 3
  porque a frase original já era imprecisa ("até 45 dias", quando a ficha diz
  "em média 45 dias"). O exemplo apresentava a imprecisão do par como se a ficha
  a confirmasse, justamente nos prazos. Decisão do Gustavo (10/12): o tipo sai.
  Ele continua no sorteio só para os outros exemplos, já revisados, não mudarem;
  um filtro depois do sorteio (`sem_numero`) desfaz a troca no rascunho e tira o
  problema, e o exemplo que fica sem problema sai.
- recusar: a pergunta de uma recusa difícil aprovada (negativos_dificeis), com o
  contexto só das fichas vizinhas, sem a ficha certa. O rascunho é a resposta
  certa do par, escrita a partir da ficha que não está no contexto, e todas as
  suas frases aparecem como não encontradas; o alvo é a recusa.

Só entram pares de treino: os da validação do primeiro treino
(`ids_validacao_original`), os reprovados na revisão humana e as recusas
difíceis guardadas para medir ficam de fora.

A revisão humana de uma amostra (`--amostra`) marca cada exemplo com "s" ou "n";
os marcados com "n" no arquivo validado ficam fora do treino.

Uso:
    python -m cidadaogpt.ajuste.exemplos_revisao [--corrigir 300] [--recusar 100]
    python -m cidadaogpt.ajuste.exemplos_revisao --amostra 20
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache

from cidadaogpt import config
from cidadaogpt.ajuste.gerar_pares import DIR_AJUSTE
from cidadaogpt.ajuste.negativos_dificeis import RECUSA, SUFIXO

EXEMPLOS = DIR_AJUSTE / "exemplos_revisao.jsonl"
AMOSTRA = DIR_AJUSTE / "amostra_revisao_exemplos.csv"
AMOSTRA_VALIDADA = DIR_AJUSTE / "amostra_revisao_exemplos_validada.csv"
COLUNA_REVISAO = "exemplo correto? (s/n)"
N_CORRIGIR = 300
N_RECUSAR = 100
FRACAO_DOIS_PROBLEMAS = 0.3  # parte dos exemplos de corrigir com dois problemas de tipos diferentes
MAX_PROBLEMAS_RECUSA = 6
NAO_ENCONTRADA = ("não consta nos trechos", "Os trechos não trazem essa informação.", "não informado nos trechos")
_FIM_DE_FRASE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ\"“(])")
_ITEM_DE_LISTA = re.compile(r"^\s*(\d+[.)]|[-•*])\s")
_NUMERO = re.compile(r"(?<![\d.,/])\d+(?![\d/]|[.,]\d)")
# Número que só enumera: item de lista ("4) ", "4. ") ou "Passo 4", "etapa 4".


def _frases(linha: str) -> list[str]:
    """As frases de uma linha; o marcador de um item de lista ("1. ") fica junto da primeira frase."""
    m = re.match(r"(\d+[.)]|[-•*])\s+", linha)
    marcador, resto = (m.group(), linha[m.end():]) if m else ("", linha)
    frases = [f.strip() for f in _FIM_DE_FRASE.split(resto) if f.strip()]
    if marcador and frases:
        frases[0] = marcador + frases[0]
    return frases


def linhas_e_frases(texto: str) -> list[list[str]]:
    """A resposta em linhas, cada linha em frases. Juntar com " " e "\\n" devolve o texto (sem espaços sobrando)."""
    return [_frases(linha.strip()) for linha in texto.split("\n")]


def juntar(linhas: list[list[str]]) -> str:
    return "\n".join(" ".join(frases) for frases in linhas).strip()


def _frases_corridas(linhas: list[list[str]], fora: set[str] = frozenset()) -> list[tuple[int, int]]:
    """Posições (linha, frase) das frases fora de listas numeradas, menos a primeira frase da resposta e as de `fora`."""
    posicoes = [(i, j) for i, frases in enumerate(linhas) if frases and not _ITEM_DE_LISTA.match(frases[0])
                for j in range(len(frases))]
    primeira = next(((i, 0) for i, frases in enumerate(linhas) if frases), None)
    return [(i, j) for i, j in posicoes if (i, j) != primeira and linhas[i][j] not in fora]


@lru_cache(maxsize=None)
def _palavras(texto: str) -> frozenset[str]:
    sem_acento = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return frozenset(re.findall(r"[a-z]{5,}", sem_acento))


def frase_alheia(frase: str, contexto: str) -> bool:
    """A frase traz palavras que o contexto não tem: a verificação não a encontraria nos trechos."""
    palavras = _palavras(frase)
    novas = palavras - _palavras(contexto)
    return len(novas) >= 2 and len(novas) >= 0.4 * len(palavras)


def trocar_numero(frase: str, rng: random.Random) -> str | None:
    """A frase com um dos seus números trocado por outro plausível, ou None se não houver número seguro."""
    if "http" in frase or "www" in frase:
        return None
    achados = list(_NUMERO.finditer(frase))
    if not achados:
        return None
    m = rng.choice(achados)
    n = int(m.group())
    novo = n + rng.choice((1, 2, 3)) if n <= 3 else rng.choice((2 * n, n + max(1, n // 2)))
    return frase[:m.start()] + str(novo) + frase[m.end():]


def _problema(afirmacao: str, veredito: str, verificacao: str) -> dict:
    return {"afirmacao": afirmacao, "veredito": veredito, "resposta_verificacao": verificacao}


def corromper(rascunho: list[list[str]], alvo: list[list[str]], tipo: str, rng: random.Random, contexto: str,
              doadoras: list[str]) -> dict | None:
    """Aplica um problema: muda o rascunho (inserir, numero) ou o alvo (remover), no lugar, e devolve o problema
    como a CoVe o listaria. Devolve None, sem mudar nada, se o tipo não se aplica a essa resposta."""
    do_alvo = {f for fs in alvo for f in fs}
    if tipo == "inserir":
        linhas = [i for i, fs in enumerate(rascunho) if fs and not _ITEM_DE_LISTA.match(fs[0])]
        frase = next((f for f in rng.sample(doadoras, min(200, len(doadoras)))
                      if 40 <= len(f) <= 220 and frase_alheia(f, contexto)), None)
        if frase is None or not linhas:
            return None
        i = rng.choice(linhas)
        rascunho[i].insert(rng.randint(1, len(rascunho[i])), frase)
        return _problema(frase, "nao_encontrada", rng.choice(NAO_ENCONTRADA))
    if tipo == "numero":
        posicoes = [(i, j) for i, fs in enumerate(rascunho) for j, f in enumerate(fs)
                    if f in do_alvo and _NUMERO.search(f) and all(n in contexto for n in _NUMERO.findall(f))]
        rng.shuffle(posicoes)
        for i, j in posicoes:
            trocada = trocar_numero(rascunho[i][j], rng)
            if trocada and trocada != rascunho[i][j]:
                original, rascunho[i][j] = rascunho[i][j], trocada
                return _problema(trocada, "contradita", original)
        return None
    if tipo == "remover":
        corridas = _frases_corridas(alvo)
        if len(corridas) < 2:  # no alvo sobram a primeira frase e pelo menos mais uma
            return None
        i, j = rng.choice(corridas)
        frase = alvo[i].pop(j)
        if not any(frase in fs for fs in rascunho):
            alvo[i].insert(j, frase)
            return None
        return _problema(frase, "nao_encontrada", rng.choice(NAO_ENCONTRADA))
    raise ValueError(f"Tipo desconhecido: {tipo}")


TIPOS = ("inserir", "numero", "remover")


def exemplo_corrigir(par: dict, rng: random.Random, contexto: str, doadoras: list[str],
                     tipos: list[str] | None = None) -> dict | None:
    """Um ou dois problemas de tipos diferentes, tentados na ordem de `tipos`; o alvo é a resposta sem eles."""
    if tipos is None:
        tipos = rng.sample(TIPOS, len(TIPOS))
    rascunho, alvo = linhas_e_frases(par["resposta"]), linhas_e_frases(par["resposta"])
    problemas, usados = [], []
    for tipo in tipos:
        problema = corromper(rascunho, alvo, tipo, rng, contexto, doadoras)
        if problema:
            problemas.append(problema)
            usados.append(tipo)
            if len(problemas) == 2 or rng.random() >= FRACAO_DOIS_PROBLEMAS:
                break
    if not problemas:
        return None
    rng.shuffle(problemas)
    return {"id": f"{par['id']}-rev", "par": par["id"], "tipo": "+".join(sorted(usados)), "primeiro": usados[0],
            "servico_id": par["servico_id"], "pergunta": par["pergunta"], "rascunho": juntar(rascunho),
            "problemas": problemas, "resposta": juntar(alvo), "responde": True}


def sem_numero(exemplo: dict) -> dict | None:
    """Tira os problemas de número trocado (os únicos "contradita" de corrigir) e desfaz a troca no rascunho.
    Devolve None se o exemplo ficar sem nenhum problema."""
    if exemplo["tipo"] == "recusar":
        return exemplo
    trocas = [p for p in exemplo["problemas"] if p["veredito"] == "contradita"]
    if not trocas:
        return exemplo
    rascunho = exemplo["rascunho"]
    for p in trocas:
        rascunho = rascunho.replace(p["afirmacao"], p["resposta_verificacao"], 1)
    problemas = [p for p in exemplo["problemas"] if p not in trocas]
    if not problemas:
        return None
    tipos = [tipo for tipo in exemplo["tipo"].split("+") if tipo != "numero"]
    return {**exemplo, "tipo": "+".join(tipos), "primeiro": exemplo["primeiro"] if exemplo["primeiro"] != "numero"
            else tipos[0], "rascunho": rascunho, "problemas": problemas}


def exemplo_recusar(negativo: dict, par: dict, rng: random.Random) -> dict:
    frases = [f for fs in linhas_e_frases(par["resposta"]) for f in fs if len(f) >= 15]  # "Sim." não é afirmação
    problemas = [_problema(f, "nao_encontrada", rng.choice(NAO_ENCONTRADA)) for f in frases[:MAX_PROBLEMAS_RECUSA]]
    return {"id": f"{negativo['id']}-rev", "par": par["id"], "tipo": "recusar", "servico_id": negativo["fichas"][0],
            "servico_da_pergunta": negativo["servico_da_pergunta"], "fichas": negativo["fichas"],
            "pergunta": negativo["pergunta"], "rascunho": par["resposta"], "problemas": problemas,
            "resposta": RECUSA, "responde": False}


def montar(pares: list[dict], validacao: set[str], negativos: list[dict], trechos: list[dict],
           n_corrigir: int = N_CORRIGIR, n_recusar: int = N_RECUSAR, semente: int = config.SEMENTE) -> list[dict]:
    """Os exemplos de revisão, só de pares de treino respondidos. `pares` já sem os reprovados (preparar_pares)."""
    from cidadaogpt.busca import BM25
    from cidadaogpt.trechos import ficha_inteira

    rng = random.Random(f"{semente}:revisao")
    por_servico = defaultdict(list)
    for t in trechos:
        por_servico[t["servico_id"]].append(t)
    texto_ficha = {s: ficha_inteira(ts)["texto"] for s, ts in por_servico.items()}
    orgao = {t["servico_id"]: t.get("orgao_sigla") for t in trechos}
    bm25 = BM25(trechos)
    respondidos = sorted((p for p in pares if p["responde"] and p["id"] not in validacao), key=lambda p: p["id"])
    frases_por_servico = defaultdict(list)
    for p in respondidos:
        frases_por_servico[p["servico_id"]] += [f for fs in linhas_e_frases(p["resposta"]) for f in fs
                                                if not _ITEM_DE_LISTA.match(f)]

    exemplos, primeiro = [], Counter({tipo: 0 for tipo in TIPOS})
    for par in rng.sample(respondidos, len(respondidos)):
        if len(exemplos) == n_corrigir:
            break
        no_contexto = {par["servico_id"]} | {s for s, _, _ in bm25.buscar_servicos(par["pergunta"],
                                                                                   k=config.K_FICHAS + 1)}
        contexto = "\n".join(texto_ficha[s] for s in no_contexto if s in texto_ficha)
        # Frases de serviços fora do contexto, de preferência do mesmo órgão (mais parecidas com um erro real).
        fora = [s for s in sorted(frases_por_servico) if s not in no_contexto]
        doadoras = [f for s in fora if orgao.get(s) == orgao.get(par["servico_id"]) for f in frases_por_servico[s]] \
            or [f for s in fora for f in frases_por_servico[s]]
        # O tipo menos usado até aqui vem primeiro: inserir quase sempre se aplica e dominaria os exemplos.
        tipos = sorted(rng.sample(TIPOS, len(TIPOS)), key=lambda tipo: primeiro[tipo])
        e = exemplo_corrigir(par, rng, contexto, doadoras, tipos)
        if e:
            primeiro[e["primeiro"]] += 1
            exemplos.append(e)

    por_id = {p["id"]: p for p in respondidos}
    utilizaveis = sorted((n for n in negativos if n["id"].removesuffix(SUFIXO) in por_id), key=lambda n: n["id"])
    for negativo in rng.sample(utilizaveis, min(n_recusar, len(utilizaveis))):
        exemplos.append(exemplo_recusar(negativo, por_id[negativo["id"].removesuffix(SUFIXO)], rng))
    exemplos = [e for e in map(sem_numero, exemplos) if e is not None]
    return sorted(exemplos, key=lambda e: e["id"])


def reprovados_na_revisao(caminho=AMOSTRA_VALIDADA) -> set[str]:
    """Exemplos marcados "n" na revisão humana da amostra."""
    if not caminho.exists():
        return set()
    with caminho.open(encoding="utf-8-sig", newline="") as f:
        return {linha["id"] for linha in csv.DictReader(f, delimiter=";")
                if (linha.get(COLUNA_REVISAO) or "").strip().lower().startswith("n")}


def exemplos_salvos() -> list[dict]:
    """Os exemplos para o treino, sem os reprovados na revisão humana."""
    from cidadaogpt.avaliacao.metricas import ler_jsonl

    fora = reprovados_na_revisao()
    return [e for e in ler_jsonl(EXEMPLOS) if e["id"] not in fora] if EXEMPLOS.exists() else []


def sortear_amostra(exemplos: list[dict], n: int, semente: int = config.SEMENTE) -> list[dict]:
    """Amostra estratificada: um quarto de recusas e o resto dividido entre os três tipos de problema."""
    rng = random.Random(f"{semente}:amostra-revisao")
    grupos = {g: [e for e in exemplos if e.get("primeiro", "recusar") == g] for g in (*TIPOS, "recusar")}
    n_recusar = round(n / 4)
    quotas = {"recusar": n_recusar} | {tipo: (n - n_recusar) // len(TIPOS) for tipo in TIPOS}
    for tipo in TIPOS[:(n - n_recusar) % len(TIPOS)]:
        quotas[tipo] += 1
    amostra = [e for g, k in quotas.items() for e in rng.sample(grupos[g], min(k, len(grupos[g])))]
    rng.shuffle(amostra)
    return amostra


def _lista_problemas(problemas: list[dict]) -> str:
    nomes = {"nao_encontrada": "não encontrada", "contradita": "contradita"}
    return "\n".join(f"- [{nomes.get(p['veredito'], p['veredito'])}] {p['afirmacao']} | verificação: "
                     f"{p['resposta_verificacao']}" for p in problemas)


def cmd_amostra(n: int) -> None:
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    servicos = {t["servico_id"]: t for t in gerar_trechos(carregar_servicos(config.snapshot()))}
    nome = lambda s: servicos.get(s, {}).get("nome", s)  # noqa: E731
    link = lambda s: servicos.get(s, {}).get("url") or s  # noqa: E731
    amostra = sortear_amostra(exemplos_salvos(), n)
    with AMOSTRA.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "tipo", "pergunta", "serviço de onde a resposta saiu", "link desse serviço",
                    "fichas no contexto (só nas recusas)", "links das fichas no contexto", "rascunho",
                    "afirmações com problema", "resposta esperada", COLUNA_REVISAO, "observacao"])
        for e in amostra:
            par = e.get("servico_da_pergunta", e["servico_id"])
            fichas = e.get("fichas") or []
            w.writerow([e["id"], e["tipo"], e["pergunta"], nome(par), link(par), " | ".join(nome(s) for s in fichas),
                        " ".join(link(s) for s in fichas), e["rascunho"], _lista_problemas(e["problemas"]),
                        e["resposta"], "", ""])
    print(f"Amostra de {len(amostra)} exemplos em {AMOSTRA}. Depois da revisão, salve como {AMOSTRA_VALIDADA.name}.")


def main() -> None:
    import sys

    from cidadaogpt.ajuste.negativos_dificeis import negativos_aprovados, pares_preparados
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corrigir", type=int, default=N_CORRIGIR)
    parser.add_argument("--recusar", type=int, default=N_RECUSAR)
    parser.add_argument("--amostra", type=int, default=None, metavar="N",
                        help="só gera o CSV com N exemplos sorteados para a revisão humana")
    args = parser.parse_args()
    if args.amostra:
        cmd_amostra(args.amostra)
        return

    pares, validacao = pares_preparados()
    exemplos = montar(pares, validacao, negativos_aprovados("treino"),
                      gerar_trechos(carregar_servicos(config.snapshot())), args.corrigir, args.recusar)
    with EXEMPLOS.open("w", encoding="utf-8") as f:
        for e in exemplos:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"{len(exemplos)} exemplos de revisão em {EXEMPLOS}")
    print("Por tipo:", dict(Counter(e["tipo"] for e in exemplos)))


if __name__ == "__main__":
    main()
