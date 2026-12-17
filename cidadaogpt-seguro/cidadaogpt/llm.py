"""Interface única para os modelos de linguagem.

Três adaptadores com o mesmo método `gerar`:
- `OpenAILLM`: modelos GPT pela Responses API (gerador de C1 a C3, reescrita,
  CoVe e avaliador);
- `DeepSeekLLM`: só para gerar os pares de treino da C4;
- `LocalLLM`: modelo aberto em 4 bits na GPU local (C4-base e, com o adaptador
  QLoRA, C4).

Uso:
    python -m cidadaogpt.llm --listar                       # modelos disponíveis para a chave OpenAI
    python -m cidadaogpt.llm --listar --provedor deepseek   # idem, para a chave do DeepSeek
"""

from __future__ import annotations

import argparse
import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass
class Saida:
    texto: str
    modelo: str                 # versão exata devolvida pelo provedor
    tokens_entrada: int
    tokens_saida: int
    latencia_s: float
    parametros: dict = field(default_factory=dict)  # parâmetros efetivamente aceitos

    def json(self) -> dict:
        return extrair_json(self.texto)

    def resumo(self) -> dict:
        d = asdict(self)
        d.pop("texto")
        return d


class LLM(Protocol):
    nome: str

    def gerar(self, instrucoes: str, entrada: str, *, esquema: dict | None = None,
              max_tokens: int = 2000) -> Saida: ...


def extrair_json(texto: str) -> dict:
    """Lê o primeiro objeto JSON do texto (tolera cercas ``` e texto em volta)."""
    texto = texto.strip()
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        pass
    sem_cerca = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto, flags=re.S)
    try:
        return json.loads(sem_cerca)
    except json.JSONDecodeError:
        pass
    inicio = texto.find("{")
    while inicio != -1:
        profundidade = 0
        for i in range(inicio, len(texto)):
            if texto[i] == "{":
                profundidade += 1
            elif texto[i] == "}":
                profundidade -= 1
                if profundidade == 0:
                    try:
                        return json.loads(texto[inicio:i + 1])
                    except json.JSONDecodeError:
                        break
        inicio = texto.find("{", inicio + 1)
    raise ValueError(f"Resposta sem JSON válido: {texto[:200]!r}")


def esquema_estrito(propriedades: dict) -> dict:
    """Esquema JSON no formato exigido pelo modo estrito: todos os campos obrigatórios."""
    return {"type": "object", "properties": propriedades,
            "required": list(propriedades), "additionalProperties": False}


# OpenAI --------------------------------------------------------------------

class OpenAILLM:
    """GPT pela Responses API. `store=False`: a OpenAI não guarda as conversas."""

    def __init__(self, modelo: str, temperatura: float | None = 0.0):
        if not modelo:
            raise ValueError("Modelo OpenAI não definido: preencha CIDADAO_MODELO_GERADOR / "
                             "CIDADAO_MODELO_AVALIADOR no .env (veja .env.exemplo).")
        from openai import OpenAI

        self.nome = modelo
        self.temperatura = temperatura
        self._aceita_temperatura: bool | None = None if temperatura is not None else False
        self.cliente = OpenAI(max_retries=5)

    def gerar(self, instrucoes: str, entrada: str, *, esquema: dict | None = None,
              max_tokens: int = 4000) -> Saida:
        import openai

        params: dict = {"model": self.nome, "instructions": instrucoes, "input": entrada,
                        "max_output_tokens": max_tokens, "store": False}
        if esquema is not None:
            params["text"] = {"format": {"type": "json_schema", "name": "saida",
                                         "schema": esquema, "strict": True}}
        if self._aceita_temperatura is not False:
            params["temperature"] = self.temperatura

        inicio = time.perf_counter()
        try:
            resposta = self.cliente.responses.create(**params)
            if "temperature" in params:
                self._aceita_temperatura = True
        except openai.BadRequestError as erro:
            # Modelos de raciocínio recusam `temperature`: registra e repete sem ele.
            if "temperature" in params and "temperature" in str(erro):
                self._aceita_temperatura = False
                params.pop("temperature")
                inicio = time.perf_counter()
                resposta = self.cliente.responses.create(**params)
            else:
                raise
        latencia = time.perf_counter() - inicio

        if resposta.status == "incomplete":
            motivo = getattr(resposta.incomplete_details, "reason", None)
            raise RuntimeError(f"Resposta incompleta do modelo {self.nome}: {motivo}")
        uso = resposta.usage
        aceitos = {"temperature": params.get("temperature"), "max_output_tokens": max_tokens,
                   "json_schema": esquema is not None}
        return Saida(texto=resposta.output_text, modelo=resposta.model,
                     tokens_entrada=uso.input_tokens if uso else 0,
                     tokens_saida=uso.output_tokens if uso else 0,
                     latencia_s=latencia, parametros=aceitos)


# DeepSeek ------------------------------------------------------------------------

class DeepSeekLLM:
    """Modelo do DeepSeek pela API de Chat Completions, que aceita o cliente da OpenAI.

    Usado só para gerar os pares de treino da C4. Os termos da API do DeepSeek (seção 4.2,
    em vigor desde 29/04/2026) permitem usar as saídas para treinar outros modelos; os da
    OpenAI não permitem. A chave fica em DEEPSEEK_API_KEY, no .env.
    """

    URL = "https://api.deepseek.com"

    def __init__(self, modelo: str, temperatura: float = 1.0, cliente=None):
        if not modelo:
            raise ValueError("Modelo do DeepSeek não definido. Para ver os disponíveis: "
                             "python -m cidadaogpt.llm --listar --provedor deepseek")
        self.nome = modelo
        self.temperatura = temperatura
        self.cliente = cliente or _cliente_deepseek()

    def gerar(self, instrucoes: str, entrada: str, *, esquema: dict | None = None,
              max_tokens: int = 4000) -> Saida:
        params: dict = {"model": self.nome, "max_tokens": max_tokens, "temperature": self.temperatura}
        if esquema is not None:
            # O modo JSON do DeepSeek garante JSON válido, mas não segue um esquema: ele vai no texto.
            instrucoes += ("\n\nResponda somente com um objeto JSON válido, sem texto antes ou depois, "
                           f"neste esquema JSON:\n{json.dumps(esquema, ensure_ascii=False)}")
            params["response_format"] = {"type": "json_object"}
        params["messages"] = [{"role": "system", "content": instrucoes}, {"role": "user", "content": entrada}]

        inicio = time.perf_counter()
        resposta = self.cliente.chat.completions.create(**params)
        latencia = time.perf_counter() - inicio

        escolha = resposta.choices[0]
        if escolha.finish_reason == "length":
            raise RuntimeError(f"Resposta incompleta do modelo {self.nome}: atingiu max_tokens={max_tokens}")
        uso = resposta.usage
        aceitos = {"temperature": self.temperatura, "max_tokens": max_tokens, "json_object": esquema is not None}
        return Saida(texto=escolha.message.content or "", modelo=resposta.model,
                     tokens_entrada=uso.prompt_tokens if uso else 0,
                     tokens_saida=uso.completion_tokens if uso else 0,
                     latencia_s=latencia, parametros=aceitos)


def _cliente_deepseek():
    import os

    from openai import OpenAI

    from cidadaogpt import config  # noqa: F401  (carrega o .env)

    chave = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not chave:
        raise ValueError("Chave do DeepSeek ausente: preencha DEEPSEEK_API_KEY no .env (veja .env.exemplo).")
    return OpenAI(api_key=chave, base_url=DeepSeekLLM.URL, max_retries=5)


# Modelo local ------------------------------------------------------------------

def atencao_sem_gqa_sem_flash() -> None:
    """No PyTorch para Windows não há kernel Flash, e o kernel memory-efficient do SDPA não aceita `enable_gqa`.
    Com um exemplo sem preenchimento, o transformers pede `enable_gqa=True` (o Qwen3 tem 32 cabeças de consulta e
    8 de chave/valor), e o PyTorch cai no kernel "math", que monta a matriz de atenção inteira em fp32: numa camada
    com 3.783 tokens, 7 GB na ida e volta, contra 0,28 GB repetindo chave e valor antes (medição de 08/12/2026).
    Sem Flash, esta função faz o transformers sempre repetir chave e valor. O resultado é o mesmo.
    A função trocada recebe (máscara, chave) na versão 5.12 do experimento e (máscara, chave, valor) nas
    versões novas (5.27, instalada no notebook em 17/12/2026); a troca aceita as duas."""
    import torch
    from transformers.integrations import sdpa_attention

    if torch.cuda.is_available() and not torch.backends.cuda.is_flash_attention_available():
        sdpa_attention.use_gqa_in_sdpa = lambda *args, **kwargs: False


def instrucoes_locais(instrucoes: str, esquema: dict | None) -> str:
    """Instruções que o modelo local recebe: sem saída estruturada na API, o formato JSON vai por escrito.
    O treino do QLoRA usa esta mesma função, para o exemplo de treino ter as instruções da geração."""
    if esquema is None:
        return instrucoes
    campos = ", ".join(f'"{c}"' for c in esquema.get("properties", {}))
    return (f"{instrucoes}\n\nResponda somente com um objeto JSON válido, com os campos {campos}, "
            "sem texto antes ou depois.")


class LocalLLM:
    """Modelo aberto em 4 bits (NF4) com decodificação gulosa, determinística.

    Com `adaptador`, carrega por cima os pesos LoRA treinados (condição C4).
    O carregamento é preguiçoso: o modelo só vai para a GPU na primeira chamada.
    """

    def __init__(self, modelo: str, adaptador: Path | None = None):
        self.modelo_id = modelo
        self.adaptador = adaptador
        self.nome = modelo + (f"+{adaptador.name}" if adaptador else "")
        self._modelo = None
        self._tokenizer = None

    def _carregar(self):
        if self._modelo is not None:
            return
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        atencao_sem_gqa_sem_flash()
        quantizacao = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                         bnb_4bit_compute_dtype=torch.bfloat16,
                                         bnb_4bit_use_double_quant=True)
        self._tokenizer = AutoTokenizer.from_pretrained(self.modelo_id)
        modelo = AutoModelForCausalLM.from_pretrained(self.modelo_id, quantization_config=quantizacao,
                                                      device_map="auto")
        if self.adaptador:
            from peft import PeftModel

            modelo = PeftModel.from_pretrained(modelo, str(self.adaptador))
        modelo.eval()
        self._modelo = modelo

    def gerar(self, instrucoes: str, entrada: str, *, esquema: dict | None = None,
              max_tokens: int = 1200) -> Saida:
        import torch

        self._carregar()
        mensagens = [{"role": "system", "content": instrucoes_locais(instrucoes, esquema)},
                     {"role": "user", "content": entrada}]
        # enable_thinking=False: nos Qwen3 híbridos, desliga o bloco <think>; outros modelos ignoram.
        entradas = self._tokenizer.apply_chat_template(mensagens, add_generation_prompt=True,
                                                       return_tensors="pt", return_dict=True,
                                                       enable_thinking=False)
        entradas = {k: v.to(self._modelo.device) for k, v in entradas.items()}
        inicio = time.perf_counter()
        with torch.no_grad():
            saida = self._modelo.generate(**entradas, max_new_tokens=max_tokens, do_sample=False)
        latencia = time.perf_counter() - inicio
        n_entrada = entradas["input_ids"].shape[1]
        novos = saida[0][n_entrada:]
        texto = self._tokenizer.decode(novos, skip_special_tokens=True)
        return Saida(texto=texto, modelo=self.nome, tokens_entrada=int(n_entrada),
                     tokens_saida=int(len(novos)), latencia_s=latencia,
                     parametros={"do_sample": False, "max_new_tokens": max_tokens, "quantizacao": "nf4"})


def main() -> None:
    parser = argparse.ArgumentParser(description="Utilitários dos modelos de linguagem")
    parser.add_argument("--listar", action="store_true", help="lista os modelos disponíveis para a chave")
    parser.add_argument("--provedor", choices=["openai", "deepseek"], default="openai")
    args = parser.parse_args()
    if args.listar:
        from openai import OpenAI

        from cidadaogpt import config  # noqa: F401  (carrega o .env)

        cliente = _cliente_deepseek() if args.provedor == "deepseek" else OpenAI()
        print("\n".join(sorted(m.id for m in cliente.models.list())))


if __name__ == "__main__":
    main()
