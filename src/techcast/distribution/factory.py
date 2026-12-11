"""Monta os canais de entrega a partir da configuração.

Hoje só o Telegram, e só quando `TELEGRAM_BOT_TOKEN` está definido. Sem token, a lista é
vazia e o pipeline publica sem entregas (o feed RSS segue funcionando).
"""

import logging

from techcast.config import Settings
from techcast.distribution.base import Distributor
from techcast.distribution.telegram import TelegramDistributor

logger = logging.getLogger(__name__)


def build_distributors(settings: Settings) -> list[Distributor]:
    token = settings.telegram_bot_token
    if token is None or not token.get_secret_value():
        logger.warning("TELEGRAM_BOT_TOKEN vazio: nenhum canal de entrega ativo")
        return []
    return [TelegramDistributor(token)]
