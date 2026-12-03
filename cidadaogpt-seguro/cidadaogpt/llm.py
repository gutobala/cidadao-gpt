"""Interface única para os modelos de linguagem.

Dois adaptadores com o mesmo método `gerar`:
- `OpenAILLM`: modelos GPT pela Responses API (gerador de C1 a C3, reescrita,
  CoVe e avaliador);
- `LocalLLM`: modelo aberto em 4 bits na GPU local (C4-base e, com o adaptador
  QLoRA, C4).

Uso:
    python -m cidadaogpt.llm --listar        # modelos disponíveis para a chave OpenAI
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


# Modelo local ------------------------------------------------------------------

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
        if esquema is not None:
            campos = ", ".join(f'"{c}"' for c in esquema.get("properties", {}))
            instrucoes += (f"\n\nResponda somente com um objeto JSON válido, com os campos {campos}, "
                           "sem texto antes ou depois.")
        mensagens = [{"role": "system", "content": instrucoes}, {"role": "user", "content": entrada}]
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
    parser.add_argument("--listar", action="store_true", help="lista os modelos da OpenAI disponíveis")
    args = parser.parse_args()
    if args.listar:
        from openai import OpenAI

        from cidadaogpt import config  # noqa: F401  (carrega o .env)

        nomes = sorted(m.id for m in OpenAI().models.list())
        print("\n".join(nomes))


if __name__ == "__main__":
    main()
