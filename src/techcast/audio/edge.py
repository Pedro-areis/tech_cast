"""TTS com o edge-tts (voz neural da Microsoft, sem chave de API; ADR 0002 e 0005).

A biblioteca só tem API `async`. O contrato do `TTSProvider` é síncrono, então cada
tentativa roda num `asyncio.run()` próprio. Isso exige que não haja um laço de eventos
ativo na thread: o pipeline roda em thread (ADR 0005), nunca dentro de rota `async`.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

from techcast.audio.tts import TTSError, TTSProvider

logger = logging.getLogger(__name__)


class EdgeTTSProvider(TTSProvider):
    file_extension = "mp3"

    def __init__(
        self,
        voice: str,
        max_chars: int,
        timeout: float,
        max_attempts: int,
        retry_wait: float,
        communicate_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.voice = voice
        self.max_chars = max_chars
        self.timeout = timeout
        self.max_attempts = max_attempts
        self.retry_wait = retry_wait
        if communicate_factory is None:
            import edge_tts

            communicate_factory = edge_tts.Communicate
        self._communicate_factory = communicate_factory

    def synthesize(self, text: str) -> bytes:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            # Erro de programação (chamado de rota async), não falha de rede: sem retentativas.
            raise TTSError(
                "EdgeTTSProvider.synthesize não pode rodar com um laço de eventos ativo; "
                "chame-o em thread"
            )
        wait = self.retry_wait
        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                return asyncio.run(self._synthesize_once(text))
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "falha no TTS",
                    extra={
                        "stage": "synthesizing",
                        "attempt": attempt,
                        "max_attempts": self.max_attempts,
                        "error_type": type(exc).__name__,
                    },
                )
                if attempt < self.max_attempts:
                    time.sleep(wait)
                    wait *= 2
        raise TTSError(
            f"edge-tts falhou após {self.max_attempts} tentativa(s): "
            f"{type(last_error).__name__}: {last_error}"
        ) from last_error

    async def _synthesize_once(self, text: str) -> bytes:
        async def collect() -> bytes:
            chunks = []
            # `stream()` é um gerador assíncrono: `async for` recebe as mensagens à medida
            # que chegam. Só as de tipo "audio" trazem bytes; as outras são marcações.
            async for message in self._communicate_factory(text, self.voice).stream():
                if message.get("type") == "audio":
                    chunks.append(message["data"])
            return b"".join(chunks)

        try:
            audio = await asyncio.wait_for(collect(), timeout=self.timeout)
        except TimeoutError:
            raise TTSError(f"parte passou de {self.timeout} s sem terminar") from None
        if not audio:
            raise TTSError("edge-tts devolveu áudio vazio")
        return audio
