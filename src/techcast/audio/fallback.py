"""TTS de reserva: usa o primário e, se ele falhar com `TTSError`, o reserva."""

import logging

from techcast.audio.tts import TTSError, TTSProvider

logger = logging.getLogger(__name__)


class FallbackTTSProvider(TTSProvider):
    def __init__(self, primary: TTSProvider, fallback: TTSProvider) -> None:
        if primary.file_extension != fallback.file_extension:
            # Partes em formatos diferentes seriam descartadas sem erro pelo `concat`.
            raise ValueError(
                "TTS principal e de reserva precisam do mesmo file_extension "
                f"({primary.file_extension!r} != {fallback.file_extension!r})"
            )
        self.primary = primary
        self.fallback = fallback
        # O trecho tem de caber nos dois; a extensão é a mesma (validada acima).
        self.max_chars = min(primary.max_chars, fallback.max_chars)
        self.file_extension = primary.file_extension

    def synthesize(self, text: str) -> bytes:
        try:
            return self.primary.synthesize(text)
        except TTSError as exc:
            logger.warning(
                "TTS principal falhou; usando o de reserva",
                extra={"stage": "synthesizing", "error_type": type(exc).__name__},
            )
            return self.fallback.synthesize(text)
