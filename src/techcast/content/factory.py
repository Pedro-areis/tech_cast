"""Monta o provedor de LLM a partir da configuração (ADR 0004).

Fica num módulo à parte para que o resto do código peça "o LLM" sem saber qual é:
trocar de provedor muda só esta função e as variáveis de ambiente.
"""

from techcast.config import Settings
from techcast.content.gemini import GeminiLLMProvider
from techcast.content.llm import FallbackLLMProvider, LLMProvider


def build_llm_provider(settings: Settings) -> LLMProvider:
    """Gemini com `LLM_MODEL`; se `LLM_FALLBACK_MODEL` estiver definido, embrulha os
    dois num `FallbackLLMProvider` (o de reserva só entra quando o principal falha)."""
    primary = GeminiLLMProvider.from_settings(settings)
    fallback_model = settings.llm_fallback_model.strip()
    if not fallback_model or fallback_model == primary.model:
        return primary
    fallback = GeminiLLMProvider.from_settings(settings, model=fallback_model)
    return FallbackLLMProvider(primary, fallback)
