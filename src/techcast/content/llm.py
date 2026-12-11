"""Interface do LLM (ADR 0004 e ADR 0005).

O contrato é genérico: o provedor só recebe um prompt e devolve texto. Prompts,
validação do JSON com Pydantic e novas tentativas por resposta inválida ficam em
`content/`, escritos uma vez só; trocar de LLM exige só uma nova implementação que
transporte o texto. Já as novas tentativas por erro de transporte (503, 429) ficam
dentro de cada provedor, porque só ele sabe quais erros são passageiros.
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str  # o modelo que respondeu de fato (útil quando o de reserva entra)
    input_tokens: int
    output_tokens: int  # inclui os tokens de raciocínio, quando o provedor os informa


class LLMError(Exception):
    """O provedor não conseguiu uma resposta (erros passageiros esgotados, pedido
    recusado, chave inválida...). Cada provedor converte os erros da sua biblioteca
    nesta exceção, para que o resto do código não dependa de `httpx` nem de SDKs."""


class LLMProvider(ABC):
    @abstractmethod
    def complete(self, prompt: str, *, json_schema: dict[str, Any] | None = None) -> LLMResponse:
        """Envia o prompt e devolve a resposta em texto.

        `json_schema` (ex.: `Script.model_json_schema()`) pede ao provedor que responda
        em JSON nesse formato, quando ele oferece isso. Mesmo assim, quem chama valida a
        resposta com Pydantic: o esquema é um pedido, não uma garantia.

        Levanta `LLMError` quando não conseguir uma resposta depois das suas tentativas.
        """


class FallbackLLMProvider(LLMProvider):
    """Tenta o provedor principal e, se ele falhar, o de reserva (ADR 0004).

    Cumpre o mesmo contrato, então o resto do código não sabe que existem dois.
    """

    def __init__(self, primary: LLMProvider, fallback: LLMProvider) -> None:
        self.primary = primary
        self.fallback = fallback

    def complete(self, prompt: str, *, json_schema: dict[str, Any] | None = None) -> LLMResponse:
        try:
            return self.primary.complete(prompt, json_schema=json_schema)
        except Exception as exc:
            # Só o tipo do erro vai para o log: a mensagem pode trazer a URL da chamada,
            # e algumas APIs põem a chave na URL.
            logger.warning(
                "LLM principal falhou; usando o de reserva",
                extra={"error_type": type(exc).__name__},
            )
            return self.fallback.complete(prompt, json_schema=json_schema)
