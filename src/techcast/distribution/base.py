"""Interface dos canais de entrega por usuário (RF23 a RF25, ADR 0005).

O `Distributor` entrega um episódio a um usuário ("push"), e cada entrega vira uma
`Delivery` com status (RF24). O feed RSS do Spotify não é um `Distributor`: ele é "pull",
uma rota web que lista os episódios publicados, sem destinatário (Fase 7).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from techcast.users.models import UserChannel


@dataclass(frozen=True)
class SourceRef:
    """Fonte citada no episódio (rastreabilidade): vai na legenda da mensagem."""

    title: str
    url: str
    source_name: str
    published_at: datetime


@dataclass(frozen=True)
class EpisodeToSend:
    episode_id: int
    title: str
    audio: bytes
    audio_filename: str
    sources: list[SourceRef] = field(default_factory=list)


@dataclass(frozen=True)
class Recipient:
    user_id: int
    # Chat ID do Telegram (ou o endereço do canal). Dado pessoal: nunca vai para o log;
    # para identificar o destinatário no log, use `user_id`. `repr=False` o esconde
    # também do `repr()` do objeto, que costuma aparecer em mensagens de erro.
    address: str = field(repr=False)


class Distributor(ABC):
    channel: UserChannel  # qual canal esta implementação atende

    @abstractmethod
    def deliver(self, episode: EpisodeToSend, recipient: Recipient) -> None:
        """Entrega o episódio a um destinatário. Uma falha levanta exceção; o pipeline
        a registra na `Delivery` daquele usuário e segue para os próximos."""
