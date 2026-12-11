"""Vínculo do usuário ao bot por polling (RF03, P3): `/start <token>` liga o chat ao cadastro.

Sem servidor público: o job consulta `getUpdates` de tempos em tempos (Fase 7).
"""

import logging

import httpx
from pydantic import SecretStr
from sqlalchemy import select

from techcast.distribution.telegram import API_URL
from techcast.users.models import User

logger = logging.getLogger(__name__)

HELP_TEXT = (
    "Olá! Para receber o TechCast, abra o link de convite que você recebeu "
    "(ele termina com ?start=<código>). Se ele não funcionar, peça um novo ao administrador."
)
ALREADY_LINKED_TEXT = "Você já está cadastrado: o TechCast chega aqui toda semana."
LINKED_TEXT = "Pronto! Você vai receber o TechCast aqui toda semana."


class TelegramLinkPoller:
    def __init__(
        self,
        bot_token: SecretStr,
        session_factory,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._token = bot_token
        self._session_factory = session_factory
        self._transport = transport
        # Guardado em memória: ao reiniciar, o Telegram reentrega os updates não
        # confirmados e o vínculo é idempotente (o token já foi apagado).
        self._offset: int | None = None

    def poll(self) -> int:
        """Processa os updates pendentes. Devolve quantos vínculos fez."""
        try:
            updates = self._call("getUpdates", {"timeout": 0, **self._offset_param()})
        except (httpx.HTTPError, ValueError) as exc:
            # Nunca `str(exc)`: a mensagem do httpx cita a URL, que contém o token.
            logger.warning("getUpdates falhou", extra={"error": type(exc).__name__})
            return 0
        if not isinstance(updates, list):
            logger.warning("getUpdates devolveu uma resposta inesperada")
            return 0
        linked = 0
        for update in updates:
            message = update.get("message") or {}
            text, chat = message.get("text"), message.get("chat") or {}
            if not isinstance(text, str) or "id" not in chat:
                self._confirm(update)
                continue
            chat_id = str(chat["id"])
            try:
                result = self._link(text, chat_id)
            except Exception as exc:
                # Banco ocupado, por exemplo: não confirma o update, para o próximo
                # `getUpdates` entregá-lo de novo. Sem chat_id nem token no log.
                logger.warning(
                    "vínculo falhou; update será reprocessado", extra={"error": type(exc).__name__}
                )
                break
            self._confirm(update)
            if result == "linked":
                linked += 1
                self._reply(chat_id, LINKED_TEXT)
            elif result == "already":
                self._reply(chat_id, ALREADY_LINKED_TEXT)
            else:
                self._reply(chat_id, HELP_TEXT)
        if linked:
            logger.info("usuários vinculados ao Telegram", extra={"linked": linked})
        return linked

    def _offset_param(self) -> dict:
        return {} if self._offset is None else {"offset": self._offset}

    def _confirm(self, update: dict) -> None:
        """Avança o offset (confirma o update ao Telegram) só depois de processá-lo."""
        self._offset = max(self._offset or 0, int(update["update_id"]) + 1)

    def _link(self, text: str, chat_id: str) -> str:
        """Devolve "linked", "already" (chat já vinculado) ou "help"."""
        parts = text.split()
        with self._session_factory() as session:
            if len(parts) == 2 and parts[0] == "/start":
                user = session.scalar(select(User).where(User.link_token == parts[1]))
                if user is not None:
                    user.channel_address = chat_id
                    user.link_token = None
                    session.commit()
                    logger.info("chat vinculado", extra={"user_id": user.id})
                    return "linked"
            if session.scalar(select(User.id).where(User.channel_address == chat_id)) is not None:
                return "already"
        return "help"

    def _reply(self, chat_id: str, text: str) -> None:
        try:
            self._call("sendMessage", {"chat_id": chat_id, "text": text})
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("sendMessage falhou", extra={"error": type(exc).__name__})

    def _call(self, method: str, params: dict):
        url = f"{API_URL}/bot{self._token.get_secret_value()}/{method}"
        with httpx.Client(transport=self._transport, timeout=30) as client:
            response = client.post(url, json=params)
        body = response.json()  # ValueError se não for JSON
        if not isinstance(body, dict) or body.get("ok") is not True:
            raise ValueError("resposta do Telegram com ok=false")
        return body.get("result")
