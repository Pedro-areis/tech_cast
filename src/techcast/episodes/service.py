"""Criação e reprocessamento de episódios (RF20 a RF22).

Estas funções fazem commit: cada uma é uma operação completa, chamada pela CLI ou pelo
agendador, que não têm uma transação maior por cima.
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from techcast.db.base import as_utc
from techcast.episodes import state
from techcast.episodes.models import Episode
from techcast.episodes.periods import scheduled_period

logger = logging.getLogger(__name__)


class EpisodeNotFoundError(LookupError):
    def __init__(self, episode_id: int) -> None:
        super().__init__(f"Episódio {episode_id} não existe")
        self.episode_id = episode_id


def create_scheduled_episode(session: Session, now: datetime, tz: str) -> Episode | None:
    """Cria o episódio da semana. Devolve `None` se a semana já tem um (RF22).

    Quem garante a unicidade é o `UNIQUE` de `period_key` no banco: duas execuções
    simultâneas não passam juntas por uma checagem "já existe?" seguida de um insert.
    """
    start, end, period_key = scheduled_period(now, tz)
    episode = Episode(period_key=period_key, period_start=start, period_end=end)
    session.add(episode)
    try:
        session.commit()
    except IntegrityError:
        # O INSERT foi recusado: desfaz a transação para a sessão voltar a ser usável.
        session.rollback()
        logger.info("episódio da semana já existe", extra={"period_key": period_key})
        return None
    return episode


def create_manual_episode(session: Session, now: datetime, days: int = 7) -> Episode:
    """Cria um episódio avulso (sem `period_key`): os `days` dias anteriores a `now`."""
    end = as_utc(now)
    episode = Episode(period_start=end - timedelta(days=days), period_end=end)
    session.add(episode)
    session.commit()
    return episode


def retry_episode(session: Session, episode_id: int) -> Episode:
    """Volta um episódio `failed` para a etapa que falhou (RF20)."""
    episode = session.get(Episode, episode_id)
    if episode is None:
        raise EpisodeNotFoundError(episode_id)
    state.retry(episode)  # InvalidTransitionError se não está `failed`
    session.commit()
    return episode
