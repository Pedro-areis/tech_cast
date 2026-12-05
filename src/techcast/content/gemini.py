"""Provedor de LLM do Gemini, pela API REST com `httpx` (ADR 0004 e ADR 0006).

Uma chamada é um `POST` em `models/{modelo}:generateContent` com o corpo:

    {"contents": [{"parts": [{"text": "<prompt>"}]}],
     "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json",
                          "responseJsonSchema": {...}}}

e a resposta traz o texto em `candidates[0].content.parts[*].text` e a contagem de
tokens em `usageMetadata`.

Novas tentativas (ADR 0005: o provedor é quem sabe o que é passageiro): 429 (cota por
minuto), 500/502/503/504 (o Gemini devolveu 503 "alta demanda" várias vezes na Fase 1),
timeout e erro de rede. A espera dobra a cada tentativa (15 s, 30 s, 60 s...), para
não insistir num servidor sobrecarregado. Qualquer outro status (400 pedido inválido,
401/403 chave errada, 404 modelo inexistente) não melhora tentando de novo: falha na
hora.
"""

import logging
import time
from collections.abc import Callable
from typing import Any, Self

import httpx

from techcast.config import Settings
from techcast.content.llm import LLMError, LLMProvider, LLMResponse

logger = logging.getLogger(__name__)

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class GeminiLLMProvider(LLMProvider):
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        timeout: float = 180.0,
        max_attempts: int = 4,
        retry_wait: float = 15.0,
        temperature: float = 0.7,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """`transport` e `sleep` existem para os testes: um `httpx.MockTransport`
        responde no lugar da API, e um `sleep` falso evita esperar de verdade."""
        if not api_key:
            raise ValueError("GEMINI_API_KEY não definida")
        self._api_key = api_key  # "_" sinaliza: uso interno, não exponha
        self.model = model
        self.timeout = timeout
        self.max_attempts = max_attempts
        self.retry_wait = retry_wait
        self.temperature = temperature
        self.transport = transport
        self._sleep = sleep

    @classmethod
    def from_settings(cls, settings: Settings, *, model: str | None = None) -> Self:
        key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
        return cls(
            key,
            model or settings.llm_model,
            timeout=settings.llm_timeout,
            max_attempts=settings.llm_max_attempts,
            retry_wait=settings.llm_retry_wait,
        )

    def __repr__(self) -> str:
        # O repr padrão não mostraria a chave, mas deixamos explícito: nada de segredo
        # em `repr`, que aparece em tracebacks e no depurador.
        return f"GeminiLLMProvider(model={self.model!r})"

    def complete(self, prompt: str, *, json_schema: dict[str, Any] | None = None) -> LLMResponse:
        generation_config: dict[str, Any] = {"temperature": self.temperature}
        if json_schema is not None:
            # O Gemini passa a gerar só JSON nesse formato. Quem chama valida de novo
            # com Pydantic: o esquema reduz erros, mas não é garantia.
            generation_config["responseMimeType"] = "application/json"
            generation_config["responseJsonSchema"] = json_schema
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": generation_config}
        url = API_URL.format(model=self.model)
        headers = {"x-goog-api-key": self._api_key}

        last_error = ""
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            for attempt in range(1, self.max_attempts + 1):
                start = time.monotonic()
                try:
                    response = client.post(url, headers=headers, json=body)
                except httpx.TransportError as exc:  # timeout, conexão recusada, DNS...
                    last_error = type(exc).__name__
                else:
                    if response.status_code == 200:
                        return self._parse(response, time.monotonic() - start)
                    if response.status_code not in RETRYABLE_STATUS:
                        raise LLMError(
                            f"Gemini recusou o pedido ({self.model}): HTTP "
                            f"{response.status_code}: {_error_message(response)}"
                        )
                    last_error = f"HTTP {response.status_code}"

                if attempt < self.max_attempts:
                    wait = self.retry_wait * 2 ** (attempt - 1)
                    logger.warning(
                        "LLM com erro passageiro; nova tentativa",
                        extra={
                            "model": self.model,
                            "attempt": attempt,
                            "error": last_error,
                            "wait_seconds": wait,
                        },
                    )
                    self._sleep(wait)

        raise LLMError(
            f"Gemini sem resposta ({self.model}) depois de {self.max_attempts} "
            f"tentativas; último erro: {last_error}"
        )

    def _parse(self, response: httpx.Response, seconds: float) -> LLMResponse:
        data = response.json()
        candidates = data.get("candidates") or []
        if not candidates:
            # Sem candidato, o prompt foi bloqueado (filtro de segurança, por exemplo).
            reason = data.get("promptFeedback", {}).get("blockReason", "desconhecido")
            raise LLMError(f"Gemini não gerou resposta ({self.model}); bloqueio: {reason}")
        candidate = candidates[0]
        # Partes marcadas com `thought` são o raciocínio do modelo, não a resposta.
        parts = candidate.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        finish_reason = candidate.get("finishReason")
        usage = data.get("usageMetadata", {})
        result = LLMResponse(
            text=text,
            model=data.get("modelVersion") or self.model,
            input_tokens=usage.get("promptTokenCount", 0),
            output_tokens=usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
        )
        # Resposta cortada (MAX_TOKENS) ou vazia não é erro de transporte: o texto segue,
        # e a validação em `content/` recusa e tenta de novo.
        logger.info(
            "LLM respondeu",
            extra={
                "model": result.model,
                "finish_reason": finish_reason,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "seconds": round(seconds, 1),
            },
        )
        return result


def _error_message(response: httpx.Response) -> str:
    """Mensagem de erro do corpo da resposta, curta. A API do Google não devolve a
    chave no corpo, e a chave não vai na URL, então ela não vaza por aqui."""
    try:
        message = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        message = response.text
    return str(message)[:300]
