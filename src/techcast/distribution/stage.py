"""Etapa `distributing`: entrega o MP3 aos usuários ativos, um a um (RF23 a RF25).

Genérica: conhece só a interface `Distributor`. A Fase 7 acrescenta o Telegram. Como as
outras etapas, não faz commit (o pipeline grava depois), só altera os objetos da sessão.
"""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from techcast.audio.storage import AudioStorage
from techcast.content.schemas import Script
from techcast.db.base import as_utc, utc_now
from techcast.distribution.base import Distributor, EpisodeToSend, Recipient, SourceRef
from techcast.episodes import state
from techcast.episodes.models import Delivery, DeliveryStatus, Episode, EpisodeStatus
from techcast.users.models import User

logger = logging.getLogger(__name__)

STAGE = "distributing"


def run_distribution(
    episode: Episode, distributors: list[Distributor], storage: AudioStorage
) -> bool:
    """Executa a etapa. Devolve `True` se o episódio foi publicado, `False` se falhou.

    Falha individual de entrega não falha a etapa: vira `Delivery` `failed`, e o episódio
    é publicado mesmo assim (definição do PROJECT.md). O reenvio (RF24) refaz só as
    entregas que não estão `sent`.
    """
    if episode.status is not EpisodeStatus.DISTRIBUTING:
        raise state.InvalidTransitionError(episode, "distribuir")
    session = object_session(episode)
    if session is None:
        raise RuntimeError("o episódio precisa estar numa sessão para distribuir")
    log_extra = {"episode_id": episode.id, "stage": STAGE}

    if not episode.audio_path:
        return _fail(episode, "episódio sem áudio para distribuir", log_extra)
    try:
        audio = storage.load(episode.audio_path)  # `audio_path` é a key (decisão 47)
    except OSError as exc:
        return _fail(episode, f"{type(exc).__name__}: {str(exc)[:500]}", log_extra)

    package = EpisodeToSend(
        episode_id=episode.id,
        title=Script.model_validate(episode.script).title,
        audio=audio,
        audio_filename=episode.audio_path,
        sources=episode_sources(episode),
    )
    by_channel = {distributor.channel: distributor for distributor in distributors}
    existing = {d.user_id: d for d in episode.deliveries}

    sent = failed = skipped = 0
    for user in _active_users(session):
        distributor = by_channel.get(user.channel)
        if distributor is None:
            # `user_id`, e não e-mail ou chat ID: são dados pessoais (não vão para o log).
            logger.warning(
                "canal sem distribuidor; usuário ignorado",
                extra={**log_extra, "user_id": user.id, "channel": user.channel.value},
            )
            continue
        delivery = existing.get(user.id)
        if delivery is not None and delivery.status is DeliveryStatus.SENT:
            skipped += 1
            continue
        if delivery is None:
            delivery = Delivery(user_id=user.id)
            episode.deliveries.append(delivery)
        recipient = Recipient(user_id=user.id, address=user.channel_address)
        delivery.attempted_at = utc_now()
        try:
            distributor.deliver(package, recipient)
        except Exception as exc:
            # O erro pode citar o chat ID (ex.: URL ou corpo da resposta): remove antes
            # de gravar ou logar.
            message = f"{type(exc).__name__}: {str(exc)}".replace(recipient.address, "[chat]")
            delivery.status = DeliveryStatus.FAILED
            delivery.error_message = message[:500]
            failed += 1
            logger.warning(
                "entrega falhou",
                extra={**log_extra, "user_id": user.id, "error": message[:300]},
            )
        else:
            delivery.status = DeliveryStatus.SENT
            delivery.error_message = None
            sent += 1
    session.flush()

    if sent + failed == 0:
        logger.info("nenhum destinatário a entregar", extra={**log_extra, "already_sent": skipped})
    state.advance(episode)
    logger.info(
        "etapa concluída",
        extra={**log_extra, "sent": sent, "failed": failed, "already_sent": skipped},
    )
    return True


def _fail(episode: Episode, error: str, log_extra: dict) -> bool:
    logger.error("etapa falhou", extra={**log_extra, "error": error})
    state.fail(episode, error)
    return False


def _active_users(session: Session) -> list[User]:
    return list(
        session.scalars(
            select(User)
            .where(User.is_paused.is_(False), User.channel_address.is_not(None))
            .where(User.channel_address != "")
            .order_by(User.id)
        )
    )


def episode_sources(episode: Episode) -> list[SourceRef]:
    """Notícias usadas nas pautas (as que sobraram na pesquisa não são citadas)."""
    used = [link for link in episode.news_links if link.story_id is not None]
    used.sort(key=lambda link: (link.story.position, as_utc(link.news_item.published_at)))
    return [
        SourceRef(
            title=link.news_item.title,
            url=link.news_item.url,
            source_name=link.news_item.source_name,
            published_at=as_utc(link.news_item.published_at),
        )
        for link in used
    ]
