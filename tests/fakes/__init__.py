"""Implementações falsas das interfaces dos provedores, para os testes.

Cada fake herda da interface de verdade (então o Python garante que ele cumpre o
contrato), guarda as chamadas que recebeu (`calls`, `sent`...) para o teste conferir, e
aceita `fail_with`: uma exceção a levantar, para simular a falha de uma etapa.
"""

from datetime import datetime
from typing import Any

from techcast.audio.storage import AudioStorage
from techcast.audio.tts import TTSProvider
from techcast.content.llm import LLMProvider, LLMResponse
from techcast.distribution.base import Distributor, EpisodeToSend, Recipient
from techcast.news.sources import CollectedNews, NewsSource
from techcast.users.models import UserChannel


class FakeNewsSource(NewsSource):
    """Devolve as notícias que recebeu na criação, filtradas pelo intervalo pedido."""

    def __init__(self, items: list[CollectedNews], fail_with: Exception | None = None) -> None:
        self.items = items
        self.fail_with = fail_with
        self.calls: list[tuple[datetime, datetime]] = []

    def fetch(self, start: datetime, end: datetime) -> list[CollectedNews]:
        self.calls.append((start, end))
        if self.fail_with:
            raise self.fail_with
        return [item for item in self.items if start <= item.published_at < end]


class FakeLLMProvider(LLMProvider):
    """Devolve as respostas da lista, uma por chamada, na ordem.

    Uma resposta pode ser uma exceção, que é levantada naquela chamada. Assim um teste
    monta "primeiro um JSON inválido, depois um válido" ou "falha de rede e depois ok".
    """

    def __init__(self, responses: list[str | Exception], model: str = "fake-llm") -> None:
        self.responses = list(responses)
        self.model = model
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    def complete(self, prompt: str, *, json_schema: dict[str, Any] | None = None) -> LLMResponse:
        self.calls.append((prompt, json_schema))
        if not self.responses:
            raise AssertionError("FakeLLMProvider chamado mais vezes do que o previsto")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return LLMResponse(
            text=response,
            model=self.model,
            input_tokens=len(prompt.split()),
            output_tokens=len(response.split()),
        )


class FakeTTSProvider(TTSProvider):
    """Devolve bytes que identificam o trecho, sem gerar áudio de verdade."""

    file_extension = "mp3"

    def __init__(self, max_chars: int = 1000, fail_with: Exception | None = None) -> None:
        self.max_chars = max_chars
        self.fail_with = fail_with
        self.calls: list[str] = []

    def synthesize(self, text: str) -> bytes:
        if len(text) > self.max_chars:
            raise ValueError(f"trecho com {len(text)} caracteres; limite {self.max_chars}")
        self.calls.append(text)
        if self.fail_with:
            raise self.fail_with
        return f"<audio:{text}>".encode()


class InMemoryAudioStorage(AudioStorage):
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def save(self, key: str, data: bytes) -> str:
        self.files[key] = data
        return key  # decisão 48: devolve a key

    def load(self, key: str) -> bytes:
        try:
            return self.files[key]
        except KeyError:
            raise FileNotFoundError(key) from None

    def exists(self, key: str) -> bool:
        return key in self.files

    def size(self, key: str) -> int:
        return len(self.load(key))


class FakeDistributor(Distributor):
    """Guarda as entregas feitas. `fail_for` lista os `user_id` cuja entrega falha."""

    channel = UserChannel.TELEGRAM

    def __init__(self, fail_for: set[int] | None = None) -> None:
        self.fail_for = fail_for or set()
        self.sent: list[tuple[int, Recipient]] = []
        self.episodes: list[EpisodeToSend] = []  # o que cada entrega recebeu

    def deliver(self, episode: EpisodeToSend, recipient: Recipient) -> None:
        if recipient.user_id in self.fail_for:
            raise ConnectionError(f"entrega falhou para o usuário {recipient.user_id}")
        self.sent.append((episode.episode_id, recipient))
        self.episodes.append(episode)
