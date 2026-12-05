"""`GeminiLLMProvider` com a API simulada por `httpx.MockTransport` (sem rede)."""

import json
import logging

import httpx
import pytest

from techcast.config import Settings
from techcast.content.factory import build_llm_provider
from techcast.content.gemini import GeminiLLMProvider
from techcast.content.llm import FallbackLLMProvider, LLMError

API_KEY = "chave-secreta-de-teste"


def ok_body(text: str = '{"ok": true}', **extra) -> dict:
    return {
        "candidates": [
            {
                "content": {"parts": [{"text": "pensando...", "thought": True}, {"text": text}]},
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 100,
            "candidatesTokenCount": 20,
            "thoughtsTokenCount": 30,
        },
        "modelVersion": "gemini-3.6-flash",
        **extra,
    }


def make_provider(responses: list, **kwargs) -> tuple[GeminiLLMProvider, list, list]:
    """Provedor cujo transporte devolve `responses` em ordem. Cada item é um
    `httpx.Response` ou uma exceção a levantar. Devolve também os pedidos recebidos e
    as esperas pedidas ao `sleep` falso."""
    requests: list[httpx.Request] = []
    waits: list[float] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    provider = GeminiLLMProvider(
        API_KEY,
        "gemini-3.5-flash",
        max_attempts=kwargs.pop("max_attempts", 3),
        retry_wait=kwargs.pop("retry_wait", 10),
        transport=httpx.MockTransport(handler),
        sleep=waits.append,
        **kwargs,
    )
    return provider, requests, waits


def test_success_returns_text_model_and_tokens():
    provider, requests, waits = make_provider([httpx.Response(200, json=ok_body())])

    result = provider.complete("olá", json_schema={"type": "object"})

    assert result.text == '{"ok": true}'  # a parte de raciocínio (`thought`) fica de fora
    assert result.model == "gemini-3.6-flash"  # o modelo que respondeu de fato
    assert result.input_tokens == 100
    assert result.output_tokens == 50  # saída + raciocínio
    assert waits == []

    request = requests[0]
    assert request.url.path == "/v1beta/models/gemini-3.5-flash:generateContent"
    assert request.headers["x-goog-api-key"] == API_KEY
    assert API_KEY not in str(request.url)  # a chave nunca vai na URL
    body = json.loads(request.content)
    assert body["contents"][0]["parts"][0]["text"] == "olá"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseJsonSchema"] == {"type": "object"}


def test_without_schema_does_not_force_json():
    provider, requests, _ = make_provider([httpx.Response(200, json=ok_body("texto"))])

    provider.complete("olá")

    config = json.loads(requests[0].content)["generationConfig"]
    assert "responseMimeType" not in config
    assert "responseJsonSchema" not in config


def test_503_then_success_retries_with_growing_wait():
    provider, requests, waits = make_provider(
        [
            httpx.Response(503, json={"error": {"message": "alta demanda"}}),
            httpx.ReadTimeout("lento"),
            httpx.Response(200, json=ok_body()),
        ]
    )

    assert provider.complete("olá").text == '{"ok": true}'
    assert len(requests) == 3
    assert waits == [10, 20]  # espera dobra a cada tentativa


def test_persistent_429_raises_after_max_attempts_without_leaking_key(caplog):
    provider, requests, waits = make_provider([httpx.Response(429)] * 3)

    with caplog.at_level(logging.DEBUG), pytest.raises(LLMError, match="3 tentativas.*429"):
        provider.complete("olá")

    assert len(requests) == 3
    assert waits == [10, 20]  # não espera depois da última tentativa
    assert API_KEY not in caplog.text


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_non_retryable_status_fails_immediately(status):
    provider, requests, waits = make_provider(
        [httpx.Response(status, json={"error": {"message": "modelo não encontrado"}})]
    )

    with pytest.raises(LLMError, match=f"HTTP {status}: modelo não encontrado") as exc_info:
        provider.complete("olá")

    assert len(requests) == 1
    assert waits == []
    assert API_KEY not in str(exc_info.value)


def test_blocked_prompt_raises_llm_error():
    body = {"promptFeedback": {"blockReason": "SAFETY"}}
    provider, _, _ = make_provider([httpx.Response(200, json=body)])

    with pytest.raises(LLMError, match="SAFETY"):
        provider.complete("olá")


def test_truncated_response_is_returned_for_content_validation():
    body = ok_body('{"stories": [')
    body["candidates"][0]["finishReason"] = "MAX_TOKENS"
    provider, _, _ = make_provider([httpx.Response(200, json=body)])

    # Não é erro de transporte: o texto segue, e a validação em `content/` o recusa.
    assert provider.complete("olá").text == '{"stories": ['


def test_missing_key_is_rejected():
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiLLMProvider("", "gemini-3.5-flash")


def test_repr_hides_key():
    provider, _, _ = make_provider([])
    assert API_KEY not in repr(provider)


def test_factory_without_fallback_returns_gemini():
    settings = Settings(_env_file=None, gemini_api_key=API_KEY, llm_model="gemini-x")

    provider = build_llm_provider(settings)

    assert isinstance(provider, GeminiLLMProvider)
    assert provider.model == "gemini-x"


def test_factory_with_fallback_wraps_both_models():
    settings = Settings(
        _env_file=None, gemini_api_key=API_KEY, llm_model="gemini-x", llm_fallback_model="gemini-y"
    )

    provider = build_llm_provider(settings)

    assert isinstance(provider, FallbackLLMProvider)
    assert provider.primary.model == "gemini-x"
    assert provider.fallback.model == "gemini-y"


def test_settings_hide_the_key():
    settings = Settings(_env_file=None, gemini_api_key=API_KEY)
    assert API_KEY not in repr(settings)
    assert API_KEY not in str(settings.model_dump())
