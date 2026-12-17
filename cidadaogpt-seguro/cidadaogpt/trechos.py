"""Converte cada serviço da Carta em trechos (chunks) por seção.

Um serviço vira:
  - um trecho "visao_geral": nome, nomes populares, o que é, quem pode
    solicitar, custo, prazo total, validade e contato;
  - um trecho por etapa: descrição, documentos, custos, canais e prazo.

Todo trecho começa com o nome do serviço e o órgão, para que a busca e o
LLM saibam a que serviço o texto pertence.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

DIR_CORPUS = Path(__file__).resolve().parent.parent / "data" / "corpus"

RE_LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")
RE_ENFASE = re.compile(r"(\*\*|__|\*)")
RE_ESPACOS = re.compile(r"[ \t ]+")
RE_LINHAS = re.compile(r"\n\s*\n+")

TIPOS_CANAL = {
    "web": "Web",
    "web-consultar": "Web (consultar)",
    "web-acompanhar": "Web (acompanhar)",
    "web-agendar": "Web (agendar)",
    "web-declarar": "Web (declarar)",
    "web-emitir": "Web (emitir)",
    "web-inscrever-se": "Web (inscrever-se)",
    "web-simular": "Web (simular)",
    "aplicativo-movel": "Aplicativo",
    "telefone": "Telefone",
    "presencial": "Presencial",
    "e-mail": "E-mail",
    "postal": "Correios",
    "sms": "SMS",
    "fax": "Fax",
}


def snapshot_mais_recente() -> Path:
    arquivos = sorted(DIR_CORPUS.glob("servicos_*.json"))
    if not arquivos:
        raise FileNotFoundError(f"Nenhum snapshot em {DIR_CORPUS}; rode python -m cidadaogpt.coleta")
    return arquivos[-1]


def carregar_servicos(caminho: Path | None = None) -> list[dict]:
    if caminho is None:
        from cidadaogpt import config  # CIDADAO_SNAPSHOT do .env ou o mais recente

        caminho = config.snapshot()
    return json.loads(caminho.read_text(encoding="utf-8"))["servicos"]


def limpar(texto: str | None) -> str:
    """Markdown da Carta -> texto simples (mantém o texto dos links)."""
    if not texto:
        return ""
    texto = RE_LINK.sub(lambda m: m.group(1).strip() or m.group(2), texto)
    texto = RE_ENFASE.sub("", texto)
    linhas = [RE_ESPACOS.sub(" ", linha).strip() for linha in texto.splitlines()]
    texto = "\n".join(linhas)
    return RE_LINHAS.sub("\n", texto).strip()


def _unidade(unidade: str | None) -> str:
    return (unidade or "").replace("dias-uteis", "dias úteis").replace("-", " ")


def formatar_tempo(tempo: dict | None) -> str:
    """Interpreta o objeto tempoTotalEstimado da API."""
    if not tempo:
        return ""
    if tempo.get("atendimentoImediato"):
        return "atendimento imediato"
    if tempo.get("naoEstimadoAinda"):
        return "não estimado ainda"
    if ate := tempo.get("ate"):
        return f"até {ate.get('max')} {_unidade(ate.get('unidade'))}".strip()
    if entre := tempo.get("entre"):
        return f"entre {entre.get('min')} e {entre.get('max')} {_unidade(entre.get('unidade'))}".strip()
    if media := tempo.get("emMedia"):
        return f"em média {media.get('max')} {_unidade(media.get('unidade'))}".strip()
    return limpar(tempo.get("descricao"))


def _itens(objeto: dict | None, chave: str = "item") -> list:
    return (objeto or {}).get(chave) or []


def _textos_casos(casos: list[dict]) -> list[str]:
    """Casos específicos (ex.: 'Com procuração') com seus itens."""
    linhas = []
    for caso in casos or []:
        itens = []
        for valor in caso.values():
            if isinstance(valor, list):
                for item in valor:
                    if isinstance(item, dict):
                        texto = item.get("descricao") or item.get("nome")
                        if texto:
                            itens.append(limpar(texto))
        if itens:
            linhas.append(f"Caso '{limpar(caso.get('descricao'))}': " + "; ".join(itens))
    return linhas


def _texto_etapa(etapa: dict) -> str:
    partes = [f"Etapa: {limpar(etapa.get('titulo'))}"]
    if descricao := limpar(etapa.get("descricao")):
        partes.append(descricao)

    documentos = etapa.get("documentos") or {}
    docs = [limpar(d.get("nome") or d.get("descricao")) for d in documentos.get("documentos") or []]
    docs += _textos_casos(documentos.get("casos"))
    if docs := [d for d in docs if d]:
        partes.append("Documentos necessários:\n" + "\n".join(docs))

    custos = etapa.get("custos") or {}
    linhas_custo = []
    for custo in custos.get("custos") or []:
        valor = custo.get("valor") or custo.get("valorVariavel") or ""
        moeda = custo.get("moeda") or ""
        linhas_custo.append(f"{limpar(custo.get('descricao'))}: {moeda} {valor}".strip())
    linhas_custo += _textos_casos(custos.get("casos"))
    if linhas_custo:
        partes.append("Custos:\n" + "\n".join(linhas_custo))

    canais = etapa.get("canaisDePrestacao") or {}
    linhas_canal = []
    for canal in canais.get("canaisDePrestacao") or []:
        tipo = TIPOS_CANAL.get(canal.get("tipo"), canal.get("tipo") or "Canal")
        linha = f"{tipo}: {limpar(canal.get('descricao'))}"
        if canal.get("tempoEstimadoEspera"):
            linha += f" (espera estimada: {canal['tempoEstimadoEspera']} {canal.get('tempoEstimadoPeriodo') or ''})".rstrip()
        linhas_canal.append(linha)
    linhas_canal += _textos_casos(canais.get("casos"))
    if linhas_canal:
        partes.append("Canais de atendimento:\n" + "\n".join(linhas_canal))

    if prazo := formatar_tempo(etapa.get("tempoTotalEstimado")):
        partes.append(f"Prazo da etapa: {prazo}")
    return "\n".join(partes)


def _palavras_chave(servico: dict) -> list[str]:
    """Palavras-chave da Carta, sem repetições (a API às vezes lista o mesmo termo duas vezes)."""
    vistas, termos = set(), []
    for item in _itens(servico.get("palavrasChave")):
        termo = limpar(item.get("item"))
        if termo and termo.lower() not in vistas:
            vistas.add(termo.lower())
            termos.append(termo)
    return termos


def servico_para_trechos(servico: dict, palavras_chave: bool = False) -> list[dict]:
    """`palavras_chave=True` acrescenta à visão geral as palavras-chave cadastradas pelo órgão
    (opção em avaliação na validação; desligada, os trechos ficam como no índice original)."""
    servico_id = servico["id"].rsplit("/", 1)[-1]
    nome = limpar(servico.get("nome"))
    orgao = (servico.get("orgao") or {}).get("nomeOrgao", "")
    cabecalho = f"Serviço: {nome} — {orgao}"
    meta = {
        "servico_id": servico_id,
        "nome": nome,
        "orgao": orgao,
        "orgao_sigla": servico.get("_orgao_sigla"),
        "url": servico.get("url"),
        "ultima_modificacao": servico.get("_ultima_modificacao"),
        "contato": limpar(servico.get("contato")),
    }

    geral = [cabecalho]
    populares = [limpar(i.get("item")) for i in _itens(servico.get("nomesPopulares"))]
    if populares := [p for p in populares if p]:
        geral.append("Também conhecido como: " + "; ".join(populares))
    if palavras_chave and (termos := _palavras_chave(servico)):
        geral.append("Palavras-chave: " + "; ".join(termos))
    if descricao := limpar(servico.get("descricao")):
        geral.append("O que é: " + descricao)
    solicitantes = []
    for s in _itens(servico.get("solicitantes"), "solicitante"):
        texto = limpar(s.get("tipo"))
        if requisitos := limpar(s.get("requisitos")):
            texto += "\nRequisitos: " + requisitos
        solicitantes.append(texto)
    if solicitantes:
        geral.append("Quem pode utilizar: " + "\n".join(solicitantes))
    geral.append("Custo: gratuito" if str(servico.get("gratuito")).lower() == "true" else "Custo: pode haver cobrança")
    if prazo := formatar_tempo(servico.get("tempoTotalEstimado")):
        geral.append(f"Prazo total estimado: {prazo}")
    if servico.get("servicoDigital") and servico.get("linkServicoDigital"):
        geral.append(f"Pode ser feito pela internet: {servico['linkServicoDigital']}")
    if meta["contato"]:
        geral.append("Contato: " + meta["contato"])

    trechos = [{**meta, "trecho_id": f"{servico_id}-geral", "secao": "visao_geral", "texto": "\n".join(geral)}]
    for i, etapa in enumerate(servico.get("etapas") or [], 1):
        trechos.append({
            **meta,
            "trecho_id": f"{servico_id}-etapa{i}",
            "secao": f"etapa_{i}",
            "texto": cabecalho + "\n" + _texto_etapa(etapa),
        })
    return trechos


def gerar_trechos(servicos: list[dict], palavras_chave: bool = False) -> list[dict]:
    return [t for s in servicos for t in servico_para_trechos(s, palavras_chave=palavras_chave)]


def ficha_inteira(trechos_do_servico: list[dict]) -> dict:
    """Junta os trechos de um serviço (visão geral e etapas, na ordem da Carta) num só bloco.
    O cabeçalho "Serviço: ... — órgão" aparece uma vez; os metadados são os do serviço."""
    primeiro = trechos_do_servico[0]
    partes = [primeiro["texto"]]
    for t in trechos_do_servico[1:]:
        cabecalho, _, corpo = t["texto"].partition("\n")
        partes.append(corpo if cabecalho.startswith("Serviço:") else t["texto"])
    meta = {k: v for k, v in primeiro.items() if k not in ("trecho_id", "secao", "texto")}
    return {**meta, "trecho_id": f"{primeiro['servico_id']}-ficha", "secao": "ficha", "texto": "\n\n".join(partes)}


def fichas(servico_ids: list[str], todos: list[dict]) -> list[dict]:
    """Fichas inteiras dos serviços pedidos, na ordem pedida."""
    por_servico: dict[str, list[dict]] = {}
    for t in todos:
        por_servico.setdefault(t["servico_id"], []).append(t)
    return [ficha_inteira(por_servico[s]) for s in servico_ids if s in por_servico]


if __name__ == "__main__":
    trechos = gerar_trechos(carregar_servicos())
    tamanhos = sorted(len(t["texto"]) for t in trechos)
    print(f"{len(trechos)} trechos; caracteres por trecho: mediana {tamanhos[len(tamanhos) // 2]}, máximo {tamanhos[-1]}")
    print("\n--- exemplo ---\n" + trechos[0]["texto"])
