"""Monta os canais de entrega a partir da configuração.

Na Fase 6 não há canal nenhum: a lista é vazia e o pipeline publica sem entregas. A Fase 7
acrescenta o `TelegramDistributor`, quando `TELEGRAM_BOT_TOKEN` estiver definido.
"""

from techcast.config import Settings
from techcast.distribution.base import Distributor


def build_distributors(settings: Settings) -> list[Distributor]:
    return []
