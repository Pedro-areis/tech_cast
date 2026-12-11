"""Interface de síntese de voz (ADR 0002 e ADR 0005).

O contrato é síncrono. O edge-tts só oferece API `async`; a implementação dele (Fase 5)
chama `asyncio.run()` por dentro, sem mudar este contrato. Por isso o pipeline tem de
rodar numa thread (APScheduler, `BackgroundTasks`), nunca dentro de uma rota `async`.
"""

from abc import ABC, abstractmethod


class TTSProvider(ABC):
    # Atributos de classe que cada implementação define. A divisão do roteiro (RF16)
    # usa `max_chars`; a montagem com ffmpeg usa `file_extension` para saber o formato.
    max_chars: int
    file_extension: str  # "mp3" (edge-tts) ou "wav" (Piper)

    @abstractmethod
    def synthesize(self, text: str) -> bytes:
        """Converte um trecho de até `max_chars` caracteres em áudio, no formato de
        `file_extension`. Levanta exceção se não conseguir depois das suas tentativas."""


class TTSError(Exception):
    """O provedor de voz falhou depois de esgotar as suas tentativas."""
