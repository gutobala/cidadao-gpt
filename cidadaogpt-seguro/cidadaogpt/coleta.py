"""Coleta as Cartas de Serviços do gov.br para o recorte de proteção social.

Baixa os serviços de cada órgão pela API pública do Portal de Serviços,
mantém só os voltados a cidadãos, raspa a data de "Última Modificação" da
página oficial de cada serviço e grava um snapshot JSON datado.

Uso:
    python -m cidadaogpt.coleta            # grava data/corpus/servicos_<data>.json
    python -m cidadaogpt.coleta --sem-datas  # pula a raspagem das páginas
    python -m cidadaogpt.coleta --distratores  # grava data/corpus/distratores_<data>.json

Os distratores (serviços para cidadãos de outros órgãos) servem só ao teste de
robustez da busca (`comparar_busca --distratores`); nunca entram na base do assistente.
Por isso o arquivo deles não se chama servicos_*.json, que seria lido como snapshot.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import time
from pathlib import Path

import requests

API_ORGAO = "https://www.servicos.gov.br/api/v1/servicos/orgao/{siorg}"

# Códigos SIORG obtidos na API do SIORG (estruturaorganizacional.dados.gov.br).
ORGAOS = {
    "1934": "INSS",
    "308820": "MTE",
    "308796": "MDS",
    "91": "CAIXA",
}
# Órgãos fora do recorte, usados como distratores no teste de robustez da busca.
ORGAOS_DISTRATORES = {
    "77": "RFB",
    "324": "PF",
    "244": "MEC",
    "304": "MS",
}
SEGMENTO_CIDADAOS = "Cidadãos"
USER_AGENT = "cidadaogpt-coleta/0.1 (projeto academico)"
RE_ULTIMA_MODIFICACAO = re.compile(r"Última Modificação:\s*(\d{2})/(\d{2})/(\d{4})")

RAIZ = Path(__file__).resolve().parent.parent
DIR_CORPUS = RAIZ / "data" / "corpus"


def baixar_orgao(sessao: requests.Session, siorg: str) -> list[dict]:
    resposta = sessao.get(API_ORGAO.format(siorg=siorg), timeout=300)
    resposta.raise_for_status()
    return resposta.json().get("resposta") or []


def e_para_cidadaos(servico: dict) -> bool:
    itens = (servico.get("segmentosDaSociedade") or {}).get("item") or []
    return any(item.get("item") == SEGMENTO_CIDADAOS for item in itens)


def ultima_modificacao(sessao: requests.Session, url: str) -> str | None:
    """Data ISO da 'Última Modificação' exibida na página do serviço."""
    try:
        resposta = sessao.get(url, timeout=60)
    except requests.RequestException:
        return None
    if resposta.status_code != 200:
        return None
    achado = RE_ULTIMA_MODIFICACAO.search(resposta.text)
    if not achado:
        return None
    dia, mes, ano = achado.groups()
    return f"{ano}-{mes}-{dia}"


def coletar(com_datas: bool = True, pausa: float = 0.3, orgaos: dict[str, str] = ORGAOS) -> dict:
    sessao = requests.Session()
    sessao.headers["User-Agent"] = USER_AGENT

    servicos: list[dict] = []
    resumo: dict[str, dict] = {}
    for siorg, sigla in orgaos.items():
        todos = baixar_orgao(sessao, siorg)
        cidadaos = [s for s in todos if e_para_cidadaos(s)]
        resumo[siorg] = {"sigla": sigla, "total": len(todos), "cidadaos": len(cidadaos)}
        print(f"{sigla:<6} SIORG {siorg:<7} {len(todos):>4} serviços, {len(cidadaos):>4} para cidadãos")
        for servico in cidadaos:
            servico["_siorg"] = siorg
            servico["_orgao_sigla"] = sigla
            servicos.append(servico)

    if com_datas:
        print(f"Raspando 'Última Modificação' de {len(servicos)} páginas...")
        for i, servico in enumerate(servicos, 1):
            url = servico.get("url")
            servico["_ultima_modificacao"] = ultima_modificacao(sessao, url) if url else None
            if i % 25 == 0:
                print(f"  {i}/{len(servicos)}")
            time.sleep(pausa)
        sem_data = sum(1 for s in servicos if not s.get("_ultima_modificacao"))
        print(f"Páginas sem data encontrada: {sem_data}")

    return {
        "coletado_em": dt.date.today().isoformat(),
        "fonte": API_ORGAO,
        "segmento": SEGMENTO_CIDADAOS,
        "orgaos": resumo,
        "total_servicos": len(servicos),
        "servicos": servicos,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sem-datas", action="store_true", help="não raspa as páginas HTML")
    parser.add_argument("--distratores", action="store_true",
                        help="baixa os órgãos distratores (sem datas) para o teste de robustez da busca")
    parser.add_argument("--saida", type=Path, default=None, help="arquivo JSON de saída")
    args = parser.parse_args()

    if args.distratores:
        snapshot = coletar(com_datas=False, orgaos=ORGAOS_DISTRATORES)
        prefixo = "distratores"
    else:
        snapshot = coletar(com_datas=not args.sem_datas)
        prefixo = "servicos"
    saida = args.saida or DIR_CORPUS / f"{prefixo}_{snapshot['coletado_em']}.json"
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Snapshot com {snapshot['total_servicos']} serviços gravado em {saida}")


if __name__ == "__main__":
    main()
