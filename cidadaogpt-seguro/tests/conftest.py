"""Peças de teste: um LLM falso, guiado pelo esquema JSON pedido, e um buscador só com BM25."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cidadaogpt.busca import BM25
from cidadaogpt.hibrida import Recuperado
from cidadaogpt.llm import Saida


def pytest_configure(config):
    """A pasta temporária dos testes (--basetemp=cache/pytest, no pytest.ini) fica dentro de cache/,
    que não vai para o git. Numa cópia nova do repositório, cria a pasta-mãe antes de o pytest usá-la."""
    if config.option.basetemp:
        Path(config.option.basetemp).parent.mkdir(parents=True, exist_ok=True)


class LLMRoteiro:
    """Responde conforme os campos do esquema pedido; registra cada chamada."""

    def __init__(self, nome="falso", veredito="sustentada", responde=True):
        self.nome = nome
        self.veredito = veredito
        self.responde = responde
        self.chamadas: list[tuple[str, str]] = []

    def gerar(self, instrucoes, entrada, *, esquema=None, max_tokens=2000):
        self.chamadas.append((instrucoes, entrada))
        campos = set((esquema or {}).get("properties", {}))
        if "pergunta_normalizada" in campos:
            dados = {"pergunta_normalizada": "Como pedir o seguro-desemprego?",
                     "variacoes": ["seguro-desemprego", "pedir seguro desemprego demitido"]}
        elif "servicos_usados" in campos:
            ids = [p.split('"')[0] for p in entrada.split('servico_id="')[1:]]
            dados = {"resposta": "Peça pelo app Carteira de Trabalho Digital em até 120 dias.",
                     "responde": self.responde, "servicos_usados": ids[:1]}
        elif "itens" in campos:
            dados = {"itens": [{"afirmacao": "O pedido é pelo app", "pergunta": "Qual o canal do pedido?"},
                               {"afirmacao": "O prazo é de 120 dias", "pergunta": "Qual o prazo?"}]}
        elif "respostas" in campos:
            dados = {"respostas": [{"n": 1, "resposta": "pelo app"}, {"n": 2, "resposta": "120 dias"}]}
        elif "vereditos" in campos:
            dados = {"vereditos": [{"n": 1, "veredito": "sustentada"}, {"n": 2, "veredito": self.veredito}]}
        elif "raciocinio" in campos:
            dados = {"raciocinio": "passo a passo", "resposta": "Resposta C1 com CoT.", "responde": True}
        else:
            dados = {"resposta": "Resposta C1.", "responde": True}
        return Saida(texto=json.dumps(dados, ensure_ascii=False), modelo=self.nome,
                     tokens_entrada=100, tokens_saida=20, latencia_s=0.01)


class BuscadorBM25:
    """Mesma interface da BuscaHibrida, sem GPU."""

    def __init__(self, trechos):
        self.bm25 = BM25(trechos)
        self.trechos = trechos

    def buscar_trechos(self, consultas, k=5):
        if isinstance(consultas, str):
            consultas = [consultas]
        notas = [max(v) for v in zip(*(self.bm25.pontuar(c) for c in consultas))]
        ordem = sorted(range(len(self.trechos)), key=lambda i: -notas[i])[:k]
        return [Recuperado(self.trechos[i], notas[i], {"bm25": notas[i], "densa": 0.8}) for i in ordem]

    @staticmethod
    def confianca(recuperados):
        return recuperados[0].notas["densa"] if recuperados else 0.0


@pytest.fixture(scope="session")
def trechos():
    from cidadaogpt import config
    from cidadaogpt.trechos import carregar_servicos, gerar_trechos

    return gerar_trechos(carregar_servicos(config.snapshot()))


@pytest.fixture(scope="session")
def buscador_bm25(trechos):
    return BuscadorBM25(trechos)
