"""Interface do armazenamento dos MP3 (RF17, ADR 0005).

A implementação local (`LocalAudioStorage`, Fase 5) grava na pasta de `AUDIO_DIR`.
Trocar por um armazenamento remoto exige só uma nova implementação.
"""

from abc import ABC, abstractmethod


class AudioStorage(ABC):
    @abstractmethod
    def save(self, key: str, data: bytes) -> str:
        """Grava o áudio sob `key` (ex.: `techcast-2026-W46.mp3`, único por episódio,
        como pede o Spotify) e devolve onde ele ficou. Sobrescreve se já existir, para
        que o reprocessamento da etapa de áudio possa gravar de novo."""

    @abstractmethod
    def load(self, key: str) -> bytes:
        """Lê o áudio gravado. Levanta `FileNotFoundError` se `key` não existir."""

    @abstractmethod
    def exists(self, key: str) -> bool: ...
