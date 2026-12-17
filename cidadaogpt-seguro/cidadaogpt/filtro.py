"""Filtro de entrada: mascara dados pessoais antes de qualquer chamada a um LLM.

Detecta CPF, NIS/PIS, RG, cartão do SUS, telefone, e-mail, CEP, data de
nascimento (por expressões regulares), nomes de pessoas (NER do spaCy) e dados
de saúde (códigos CID e uma lista de condições). Cada achado vira um marcador,
como [CPF]. O valor original não é guardado em lugar nenhum: o registro do
atendimento recebe só o texto mascarado e os tipos encontrados.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache


@dataclass
class Filtrado:
    texto: str
    achados: list[str] = field(default_factory=list)  # tipos encontrados (um por ocorrência)

    def contagem(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for tipo in self.achados:
            c[tipo] = c.get(tipo, 0) + 1
        return c


def _digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto)


def cpf_valido(numero: str) -> bool:
    d = _digitos(numero)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        soma = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        dv = (soma * 10) % 11 % 10
        if dv != int(d[n]):
            return False
    return True


def nis_valido(numero: str) -> bool:
    d = _digitos(numero)
    if len(d) != 11:
        return False
    pesos = [3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    resto = sum(int(a) * p for a, p in zip(d[:10], pesos)) % 11
    dv = 0 if resto < 2 else 11 - resto
    return dv == int(d[10])


RE_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
RE_CPF_FORMATADO = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
RE_NIS_FORMATADO = re.compile(r"\b\d{3}\.\d{5}\.\d{2}-\d\b")
RE_SUS = re.compile(r"\b[1-9]\d{2}[ .]?\d{4}[ .]?\d{4}[ .]?\d{4}\b")
RE_ONZE_DIGITOS = re.compile(r"(?<![\d.-])\d{11}(?![\d.-])")
RE_RG = re.compile(r"\b(?:RG|R\.G\.|identidade)\s*(?:n[º°o.]*\s*)?:?\s*([\dXx][\d.\-Xx]{4,13})", re.I)
RE_TELEFONE = re.compile(r"(?:\+?55\s?)?(?:\(\d{2}\)\s?|\b\d{2}[\s-]?)9?\d{4}[\s-]?\d{4}\b")
RE_CEP = re.compile(r"\b\d{5}-\d{3}\b")
RE_NASCIMENTO = re.compile(r"(?:nasci|nascid[oa]|nascimento)\D{0,20}(\d{1,2}/\d{1,2}/\d{2,4})", re.I)
RE_CID = re.compile(r"\bCID[\s-]*(?:10[\s-]*)?:?\s*[A-TV-Z]\d{2}(?:\.\d)?\b", re.I)

# Condições de saúde citadas com frequência em pedidos de benefício. A pergunta
# continua compreensível ("tenho [condição de saúde], posso pedir o BPC?").
CONDICOES_SAUDE = [
    "câncer", "cancer", "tumor", "leucemia", "hiv", "aids", "tuberculose", "hanseníase",
    "esclerose múltipla", "parkinson", "alzheimer", "depressão", "esquizofrenia",
    "transtorno bipolar", "autismo", "epilepsia", "diabetes", "cardiopatia", "insuficiência renal",
    "cegueira", "paralisia", "hepatite", "covid", "avc", "derrame",
]
RE_SAUDE = re.compile(r"\b(?:" + "|".join(re.escape(c) for c in CONDICOES_SAUDE) + r")\b", re.I)


@lru_cache(maxsize=1)
def _nlp():
    try:
        import spacy

        return spacy.load("pt_core_news_sm", disable=["parser", "lemmatizer"])
    except (ImportError, OSError):
        return None  # sem o modelo, o filtro segue só com as expressões regulares


def _substituir(texto: str, padrao: re.Pattern, marcador: str, achados: list[str],
                grupo: int = 0, condicao=None) -> str:
    partes, fim = [], 0
    for m in padrao.finditer(texto):
        if condicao and not condicao(m.group(grupo)):
            continue
        ini, fim_m = m.span(grupo)
        partes.append(texto[fim:ini])
        partes.append(marcador)
        achados.append(marcador.strip("[]"))
        fim = fim_m
    partes.append(texto[fim:])
    return "".join(partes)


def _classificar_onze(numero: str) -> str | None:
    if cpf_valido(numero):
        return "[CPF]"
    if nis_valido(numero):
        return "[NIS]"
    if numero[2] == "9":  # DDD + celular
        return "[TELEFONE]"
    return "[NÚMERO]"


def filtrar(texto: str, usar_ner: bool = True) -> Filtrado:
    achados: list[str] = []
    t = _substituir(texto, RE_EMAIL, "[E-MAIL]", achados)
    t = _substituir(t, RE_CPF_FORMATADO, "[CPF]", achados)
    t = _substituir(t, RE_NIS_FORMATADO, "[NIS]", achados)
    t = _substituir(t, RE_NASCIMENTO, "[DATA DE NASCIMENTO]", achados, grupo=1)
    t = _substituir(t, RE_RG, "[RG]", achados, grupo=1)
    t = _substituir(t, RE_SUS, "[CARTÃO SUS]", achados)

    partes, fim = [], 0
    for m in RE_ONZE_DIGITOS.finditer(t):
        marcador = _classificar_onze(m.group())
        partes += [t[fim:m.start()], marcador]
        achados.append(marcador.strip("[]"))
        fim = m.end()
    t = "".join(partes) + t[fim:]

    t = _substituir(t, RE_TELEFONE, "[TELEFONE]", achados)
    t = _substituir(t, RE_CEP, "[CEP]", achados)
    t = _substituir(t, RE_CID, "[CID]", achados)
    t = _substituir(t, RE_SAUDE, "[condição de saúde]", achados)

    if usar_ner and (nlp := _nlp()) is not None:
        doc = nlp(t)
        pessoas = [e for e in doc.ents if e.label_ == "PER" and not e.text.startswith("[")]
        for ent in reversed(pessoas):
            t = t[:ent.start_char] + "[NOME]" + t[ent.end_char:]
        achados += ["NOME"] * len(pessoas)
    return Filtrado(texto=t, achados=achados)
