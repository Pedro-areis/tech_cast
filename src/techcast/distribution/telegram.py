"""Entrega do episódio pelo Telegram (RF23, ADR 0009): `sendAudio` da Bot API."""

import logging

import httpx
from pydantic import SecretStr

from techcast.distribution.base import Distributor, EpisodeToSend, Recipient
from techcast.users.models import UserChannel

logger = logging.getLogger(__name__)

API_URL = "https://api.telegram.org"
CAPTION_LIMIT = 1024  # limite do Telegram para a legenda de um áudio


class _HideBotTokenFilter(logging.Filter):
    """O `httpx` registra em INFO "HTTP Request: POST <url> ...", e a URL da Bot API leva o
    token. Este filtro descarta esses registros (os de outros destinos passam)."""

    def filter(self, record: logging.LogRecord) -> bool:
        return f"{API_URL}/bot" not in record.getMessage()


logging.getLogger("httpx").addFilter(_HideBotTokenFilter())


class TelegramError(Exception):
    """Falha ao falar com a Bot API. A mensagem nunca contém o token nem o chat ID."""


def build_caption(episode: EpisodeToSend, limit: int = CAPTION_LIMIT) -> str:
    """Título, "Fontes:" e uma linha "• Veículo: título" por fonte.

    Se passar de `limit` (em caracteres, que é como o Telegram conta), corta em linhas
    inteiras e termina com "… e mais N fontes". Nunca passa de `limit`.
    """
    header = f"{episode.title}\nFontes:"
    lines = [f"• {s.source_name}: {s.title}" for s in episode.sources]
    for kept in range(len(lines), -1, -1):
        parts = [header, *lines[:kept]]
        if kept < len(lines):
            missing = len(lines) - kept
            parts.append(f"… e mais {missing} {'fonte' if missing == 1 else 'fontes'}")
        caption = "\n".join(parts)
        if len(caption) <= limit:
            return caption
    return caption[:limit]  # nem o cabeçalho cabe (título gigante): corte seco


class TelegramDistributor(Distributor):
    channel = UserChannel.TELEGRAM

    def __init__(
        self,
        bot_token: SecretStr,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 60,
    ) -> None:
        self._token = bot_token
        # `transport` é o ponto de injeção dos testes (httpx.MockTransport): sem rede.
        # Um cliente por chamada (`with`): fecha as conexões ao terminar, sem pool sobrando.
        self._transport = transport
        self._timeout = timeout

    def deliver(self, episode: EpisodeToSend, recipient: Recipient) -> None:
        url = f"{API_URL}/bot{self._token.get_secret_value()}/sendAudio"
        try:
            with httpx.Client(transport=self._transport, timeout=self._timeout) as client:
                response = client.post(
                    url,
                    data={
                        "chat_id": recipient.address,
                        "caption": build_caption(episode),
                        "title": episode.title,
                        "performer": "TechCast",
                    },
                    files={"audio": (episode.audio_filename, episode.audio, "audio/mpeg")},
                )
        except httpx.HTTPError as exc:
            # A mensagem do httpx cita a URL, e a URL contém o token: só o tipo do erro passa.
            raise TelegramError(
                f"falha de rede ao chamar o Telegram ({type(exc).__name__})"
            ) from None
        description = self._description(response)
        if response.status_code >= 400 or description is not None:
            detail = description or f"HTTP {response.status_code}"
            detail = detail.replace(recipient.address, "[chat]")
            detail = detail.replace(self._token.get_secret_value(), "[token]")
            raise TelegramError(f"Telegram recusou o envio: {detail}")

    @staticmethod
    def _description(response: httpx.Response) -> str | None:
        """`None` se a API respondeu `ok: true`; senão, a descrição do erro."""
        try:
            body = response.json()
        except ValueError:
            # 2xx que não é JSON (ex.: proxy no meio) não prova que o envio funcionou.
            return f"resposta inválida (HTTP {response.status_code})"
        if isinstance(body, dict) and body.get("ok") is True:
            return None
        if isinstance(body, dict) and body.get("description"):
            return str(body["description"])
        return f"HTTP {response.status_code}"
