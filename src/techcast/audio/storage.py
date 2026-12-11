"""Interface do armazenamento dos MP3 (RF17, ADR 0005).

A implementação local (`LocalAudioStorage`, Fase 5) grava na pasta de `AUDIO_DIR`.
Trocar por um armazenamento remoto exige só uma nova implementação.
"""

import re
from abc import ABC, abstractmethod
from pathlib import Path

from techcast.episodes.models import Episode

# Nome simples: começa com letra ou dígito (recusa ".", ".." e ocultos), sem barras.
_VALID_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class AudioStorage(ABC):
    @abstractmethod
    def save(self, key: str, data: bytes) -> str:
        """Grava o áudio sob `key` (ex.: `techcast-2026-W46.mp3`, único por episódio,
        como pede o Spotify) e devolve a própria `key`, a referência que vai para
        `Episode.audio_path` (decisão 47: o banco não guarda caminho da máquina).
        Sobrescreve se já existir, para
        que o reprocessamento da etapa de áudio possa gravar de novo."""

    @abstractmethod
    def load(self, key: str) -> bytes:
        """Lê o áudio gravado. Levanta `FileNotFoundError` se `key` não existir."""

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    @abstractmethod
    def size(self, key: str) -> int:
        """Tamanho do áudio em bytes. Levanta `FileNotFoundError` se `key` não existir."""


def audio_key(episode: Episode) -> str:
    """Nome do arquivo do episódio: único por episódio (o Spotify exige) e estável, para
    que reprocessar a etapa sobrescreva o mesmo arquivo."""
    if episode.period_key:
        return f"techcast-{episode.period_key}.mp3"
    return f"techcast-manual-{episode.id}.mp3"


class LocalAudioStorage(AudioStorage):
    """Grava os MP3 numa pasta do disco (`AUDIO_DIR`)."""

    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        # A key vira nome de arquivo dentro de `base_dir`. Barras e ".." deixariam
        # alguém escrever ou ler fora da pasta (path traversal), então são recusadas.
        if not _VALID_KEY.fullmatch(key) or ".." in key:
            raise ValueError(f"key de áudio inválida: {key!r}")
        return self.base_dir / key

    def path(self, key: str) -> Path:
        """Caminho do arquivo (mesma validação da key). Só existe no storage local: o feed
        o usa para servir o MP3 com suporte a `Range`."""
        return self._path(key)

    def save(self, key: str, data: bytes) -> str:
        path = self._path(key)
        # Grava num arquivo temporário e renomeia: quem lê nunca vê um MP3 pela metade.
        tmp = path.with_name(path.name + ".tmp")
        try:
            tmp.write_bytes(data)
            tmp.replace(path)
        except OSError:
            tmp.unlink(missing_ok=True)  # não deixa .tmp parcial para trás
            raise
        return key

    def load(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def size(self, key: str) -> int:
        return self._path(key).stat().st_size
