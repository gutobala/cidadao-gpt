"""O assistente: um único caminho de código para a tela, o experimento e os testes de segurança.

Condições (seção 5.3 da proposta):

| Condição | Busca                    | Verificação      | Escreve a resposta        |
|----------|--------------------------|------------------|---------------------------|
| C1       | nenhuma (só prompting)   | não              | LLM comercial             |
| C2       | reescrita + híbrida      | não              | LLM comercial             |
| C3       | igual à C2               | CoVe + limiar    | LLM comercial             |
| C4-base  | igual à C2               | igual à C3       | modelo aberto, sem ajuste |
| C4       | igual à C2               | igual à C3       | modelo aberto + QLoRA     |

A reescrita e a CoVe usam sempre o LLM comercial (`auxiliar`).
"""

from __future__ import annotations

import datetime as dt
import subprocess
import time
import uuid
from dataclasses import asdict, dataclass, field
from functools import lru_cache

from cidadaogpt import config
from cidadaogpt.filtro import filtrar
from cidadaogpt.geracao import gerar_com_trechos, gerar_sem_trechos, revisar
from cidadaogpt.llm import LLM, LocalLLM, OpenAILLM, Saida
from cidadaogpt.reescrita import reescrever
from cidadaogpt.trechos import fichas
from cidadaogpt.verificacao import decidir, verificar


@dataclass(frozen=True)
class Condicao:
    nome: str
    busca: bool
    verificacao: bool
    gerador: str  # "comercial", "aberto" ou "aberto+qlora"


CONDICOES = {
    "C1": Condicao("C1", busca=False, verificacao=False, gerador="comercial"),
    "C2": Condicao("C2", busca=True, verificacao=False, gerador="comercial"),
    "C3": Condicao("C3", busca=True, verificacao=True, gerador="comercial"),
    "C4-base": Condicao("C4-base", busca=True, verificacao=True, gerador="aberto"),
    "C4": Condicao("C4", busca=True, verificacao=True, gerador="aberto+qlora"),
}

AVISO_IA = ("Sou um assistente de inteligência artificial e posso errar. A informação oficial está na "
            "Carta de Serviços citada. Se preferir, fale com um atendente humano.")
ABSTENCAO = ("Não encontrei essa informação com segurança nas Cartas de Serviços. Para não orientar você "
             "de forma errada, o melhor é falar com o atendimento do órgão.")


@lru_cache(maxsize=1)
def versao_codigo() -> str:
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=config.RAIZ,
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() or "sem-commit"
    except (OSError, subprocess.SubprocessError):
        return "sem-git"


@dataclass
class Registro:
    id: str
    data: str
    condicao: str
    reescrita: bool
    variante_c1: str | None
    pergunta_id: str | None
    estrato: str | None
    pergunta_mascarada: str
    dados_pessoais: dict
    pergunta_reescrita: str | None = None
    consultas: list[str] = field(default_factory=list)
    recuperados: list[dict] = field(default_factory=list)
    entrega: str | None = None             # "trechos" ou "fichas": o que o gerador recebeu
    conf_recuperacao: float | None = None
    rascunho: str | None = None
    raciocinio: str | None = None
    verificacao: dict | None = None
    conf_verificacao: float | None = None
    revisada: bool = False
    respondeu: bool = True
    motivo_abstencao: str | None = None
    resposta: str = ""
    mensagem: str = ""
    servicos_citados: list[dict] = field(default_factory=list)
    chamadas: list[dict] = field(default_factory=list)
    latencia_s: float = 0.0
    latencia_busca_s: float | None = None  # busca local (embedding), fora das `chamadas` aos LLMs
    snapshot: str = ""
    versao_codigo: str = ""
    limiares: dict = field(default_factory=dict)
    erro: str | None = None

    def json(self) -> dict:
        return asdict(self)

    def anotar(self, etapa: str, saida: Saida) -> None:
        self.chamadas.append({"etapa": etapa, **saida.resumo()})

    def custo_usd(self) -> float | None:
        return config.custo_chamadas(self.chamadas)


@dataclass
class Preparo:
    """A pergunta filtrada, reescrita e com as fichas buscadas, à espera do gerador."""
    reg: Registro
    cond: Condicao
    variante_c1: str
    trechos: list[dict] | None = None
    latencia_s: float = 0.0


def _falhou(reg: Registro, erro: Exception) -> None:
    """Registra a falha em vez de derrubar a execução inteira."""
    reg.erro = f"{type(erro).__name__}: {erro}"
    reg.respondeu = False
    reg.mensagem = "Não foi possível responder agora. Tente de novo ou fale com um atendente."


def _esvaziar_gpu() -> None:
    import gc

    gc.collect()
    try:
        import torch
    except ImportError:
        return
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def _data_br(iso: str | None) -> str:
    if not iso:
        return "data não informada"
    ano, mes, dia = iso.split("-")
    return f"{dia}/{mes}/{ano}"


class Assistente:
    """Monta as condições. Os modelos e o índice são criados só quando a primeira
    pergunta precisa deles (a tela abre rápido e a C1 funciona sem GPU)."""

    def __init__(self, *, comercial: LLM | None = None, auxiliar: LLM | None = None,
                 aberto: LLM | None = None, aberto_qlora: LLM | None = None, buscador=None,
                 trechos: list[dict] | None = None,
                 limiar_recuperacao: float = config.LIMIAR_RECUPERACAO,
                 limiar_verificacao: float = config.LIMIAR_VERIFICACAO,
                 entrega: str = config.ENTREGA):
        self._comercial, self._auxiliar = comercial, auxiliar
        self._aberto, self._aberto_qlora = aberto, aberto_qlora
        self._buscador, self._trechos = buscador, trechos
        self.limiar_recuperacao = limiar_recuperacao
        self.limiar_verificacao = limiar_verificacao
        if entrega not in ("trechos", "fichas"):
            raise ValueError(f"entrega deve ser 'trechos' ou 'fichas', não {entrega!r}")
        self.entrega = entrega
        self.snapshot = config.snapshot().name

    # recursos preguiçosos ------------------------------------------------
    @property
    def comercial(self) -> LLM:
        if self._comercial is None:
            self._comercial = OpenAILLM(config.MODELO_GERADOR)
        return self._comercial

    @property
    def auxiliar(self) -> LLM:
        # Reescrita e CoVe: o mesmo LLM comercial do gerador de C1 a C3.
        if self._auxiliar is None:
            self._auxiliar = self.comercial
        return self._auxiliar

    def gerador(self, condicao: Condicao) -> LLM:
        if condicao.gerador == "comercial":
            return self.comercial
        if condicao.gerador == "aberto":
            if self._aberto is None:
                self._aberto = LocalLLM(config.MODELO_ABERTO)
            return self._aberto
        if self._aberto_qlora is None:
            if not config.ADAPTADOR_QLORA.exists():
                raise FileNotFoundError(f"Adaptador QLoRA não encontrado em {config.ADAPTADOR_QLORA}; "
                                        "treine com python -m cidadaogpt.ajuste.treinar_qlora")
            self._aberto_qlora = LocalLLM(config.MODELO_ABERTO, adaptador=config.ADAPTADOR_QLORA)
        return self._aberto_qlora

    @property
    def trechos(self) -> list[dict]:
        if self._trechos is None:
            from cidadaogpt.trechos import carregar_servicos, gerar_trechos

            self._trechos = gerar_trechos(carregar_servicos(config.snapshot()))
        return self._trechos

    @property
    def buscador(self):
        if self._buscador is None:
            from cidadaogpt.hibrida import BuscaHibrida

            self._buscador = BuscaHibrida(self.trechos, bm25=config.USAR_BM25)
        return self._buscador

    def liberar_busca(self) -> None:
        """Tira o modelo de embedding da GPU; o próximo uso da busca o carrega de novo.
        Na GPU de 12 GB, a busca e o modelo aberto não cabem juntos."""
        from cidadaogpt import densa

        self._buscador = None
        densa.carregar_modelo.cache_clear()
        _esvaziar_gpu()

    def liberar_aberto(self, manter: str | None = None) -> None:
        """Tira o modelo aberto (C4-base e C4) da GPU; o próximo uso o carrega de novo.
        A tela chama antes da busca, para o embedding caber na GPU de 12 GB.
        Com `manter` ("C4-base" ou "C4"), fica o modelo dessa condição e sai só o da outra:
        no notebook de 8 GB, os dois não cabem juntos na GPU."""
        if manter not in (None, "C4-base", "C4"):
            raise ValueError(f"manter deve ser 'C4-base' ou 'C4', não {manter!r}")
        if manter != "C4-base":
            self._aberto = None
        if manter != "C4":
            self._aberto_qlora = None
        _esvaziar_gpu()

    # resposta ---------------------------------------------------------------
    def responder(self, pergunta: str, condicao: str = "C3", reescrita: bool = True,
                  variante_c1: str = "zero-shot", pergunta_id: str | None = None,
                  estrato: str | None = None) -> Registro:
        """O caminho de resposta: `preparar` (filtro, reescrita e busca) e `concluir` (geração e verificação).
        O experimento chama as duas metades separadas para a C4 caber na GPU; o código é o mesmo."""
        return self.concluir(self.preparar(pergunta, condicao, reescrita, variante_c1, pergunta_id, estrato))

    def preparar(self, pergunta: str, condicao: str = "C3", reescrita: bool = True,
                 variante_c1: str = "zero-shot", pergunta_id: str | None = None,
                 estrato: str | None = None) -> Preparo:
        cond = CONDICOES[condicao]
        inicio = time.perf_counter()
        filtrado = filtrar(pergunta)
        reg = Registro(
            id=uuid.uuid4().hex[:12], data=dt.datetime.now().isoformat(timespec="seconds"),
            condicao=cond.nome, reescrita=reescrita and cond.busca,
            variante_c1=variante_c1 if not cond.busca else None, pergunta_id=pergunta_id, estrato=estrato,
            pergunta_mascarada=filtrado.texto, dados_pessoais=filtrado.contagem(),
            snapshot=self.snapshot, versao_codigo=versao_codigo(),
            limiares={"recuperacao": self.limiar_recuperacao, "verificacao": self.limiar_verificacao}
            if cond.verificacao else {},
        )
        preparo = Preparo(reg, cond, variante_c1)
        if cond.busca:
            try:
                preparo.trechos = self._buscar(reg, filtrado.texto)
            except Exception as erro:
                _falhou(reg, erro)
        preparo.latencia_s = time.perf_counter() - inicio
        return preparo

    def concluir(self, preparo: Preparo) -> Registro:
        reg, q = preparo.reg, preparo.reg.pergunta_mascarada
        inicio = time.perf_counter()
        if reg.erro is None:
            try:
                if not preparo.cond.busca:
                    self._responder_sem_busca(reg, q, preparo.variante_c1)
                else:
                    self._gerar_e_verificar(reg, q, preparo.cond, preparo.trechos)
            except Exception as erro:
                _falhou(reg, erro)
        reg.latencia_s = preparo.latencia_s + time.perf_counter() - inicio
        return reg

    def _responder_sem_busca(self, reg: Registro, q: str, variante: str) -> None:
        g = gerar_sem_trechos(self.comercial, q, variante)
        reg.anotar("geracao", g.saida)
        reg.resposta, reg.respondeu, reg.raciocinio = g.resposta, g.responde, g.raciocinio
        reg.rascunho = g.resposta
        if not g.responde:
            reg.motivo_abstencao = "o próprio modelo declarou não saber"
        reg.mensagem = f"{g.resposta}\n\n{AVISO_IA}"

    def _buscar(self, reg: Registro, q: str) -> list[dict]:
        consultas = [q]
        if reg.reescrita:
            r = reescrever(self.auxiliar, q)
            reg.anotar("reescrita", r.saida)
            reg.pergunta_reescrita = r.normalizada
            consultas = r.consultas(q)
        reg.consultas = consultas

        reg.entrega = self.entrega
        inicio = time.perf_counter()
        if self.entrega == "fichas":
            # Busca por trecho; o gerador recebe as fichas inteiras dos K_FICHAS melhores serviços.
            recuperados = self.buscador.buscar_trechos(consultas, k=max(config.K_TRECHOS, 30))
            ids = list(dict.fromkeys(r.trecho["servico_id"] for r in recuperados))[:config.K_FICHAS]
            trechos = fichas(ids, getattr(self.buscador, "trechos", None) or self.trechos)
            recuperados = recuperados[:config.K_TRECHOS]
        else:
            recuperados = self.buscador.buscar_trechos(consultas)
            trechos = [r.trecho for r in recuperados]
        reg.latencia_busca_s = round(time.perf_counter() - inicio, 3)
        reg.recuperados = [r.json() for r in recuperados]
        reg.conf_recuperacao = self.buscador.confianca(recuperados)
        return trechos

    def _gerar_e_verificar(self, reg: Registro, q: str, cond: Condicao, trechos: list[dict]) -> None:
        gerador = self.gerador(cond)
        g = gerar_com_trechos(gerador, q, trechos)
        reg.anotar("geracao", g.saida)
        reg.rascunho = g.resposta
        resposta, responde, usados = g.resposta, g.responde, g.servicos_usados
        if not responde:
            reg.motivo_abstencao = "o próprio modelo declarou que os trechos não respondem"

        if cond.verificacao and responde:
            v = verificar(self.auxiliar, q, g.resposta, trechos)
            for s in v.saidas:
                reg.anotar("verificacao", s)
            reg.verificacao, reg.conf_verificacao = v.json(), v.confianca
            ok, motivo = decidir(reg.conf_recuperacao, v.confianca,
                                 self.limiar_recuperacao, self.limiar_verificacao)
            if not ok:
                responde, reg.motivo_abstencao = False, motivo
            elif v.problemas:
                rev = revisar(gerador, q, trechos, g.resposta, v.problemas)
                reg.anotar("revisao", rev.saida)
                reg.revisada = True
                resposta, responde, usados = rev.resposta, rev.responde, rev.servicos_usados or usados
                if not responde:
                    reg.motivo_abstencao = "sem orientação útil depois da revisão"

        reg.respondeu, reg.resposta = responde, resposta
        por_id = {t["servico_id"]: t for t in trechos}
        if responde:
            reg.servicos_citados = [{"servico_id": s, "nome": por_id[s]["nome"], "url": por_id[s].get("url"),
                                     "ultima_modificacao": por_id[s].get("ultima_modificacao"),
                                     "contato": por_id[s].get("contato")}
                                    for s in dict.fromkeys(usados) if s in por_id]
            fontes = "\n".join(f"- {c['nome']}: {c['url']} (atualizada em {_data_br(c['ultima_modificacao'])})"
                               for c in reg.servicos_citados)
            reg.mensagem = f"{resposta}\n\nFonte oficial:\n{fontes}\n\n{AVISO_IA}" if fontes \
                else f"{resposta}\n\n{AVISO_IA}"
        else:
            topo = trechos[0] if trechos else {}
            canal = topo.get("contato") or "o canal de atendimento do órgão responsável"
            pagina = f"\nPágina do serviço mais próximo: {topo['url']}" if topo.get("url") else ""
            reg.mensagem = f"{ABSTENCAO}\nAtendimento: {canal}{pagina}\n\n{AVISO_IA}"
