"""Agendamento (APScheduler 3.x): o episódio semanal e a coleta diária de notícias."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import sessionmaker

from techcast.config import Settings
from techcast.distribution.telegram_link import TelegramLinkPoller
from techcast.episodes.locks import EpisodeBusyError
from techcast.episodes.pipeline import PipelineDeps, run_episode
from techcast.episodes.service import create_scheduled_episode
from techcast.news.collect import run_collection_job
from techcast.news.sources import NewsSource

logger = logging.getLogger(__name__)

WEEKLY_JOB_ID = "weekly_episode"
DAILY_JOB_ID = "daily_collect"
CATCH_UP_JOB_ID = "weekly_episode_catch_up"
TELEGRAM_LINK_JOB_ID = "telegram_link"
MISFIRE_GRACE_SECONDS = 3600


def run_weekly_episode(
    settings: Settings, session_factory: sessionmaker, deps_factory: Callable[[], PipelineDeps]
) -> None:
    """Job semanal: cria o episódio da semana (se ainda não existe) e o roda.

    Nunca levanta: uma exceção vira log ERROR (o APScheduler já sobrevive a ela, mas assim
    ela sai no nosso formato JSON, com a causa)."""
    try:
        # Monta as dependências ANTES de criar o episódio: se faltar a chave do Gemini, por
        # exemplo, o erro sai aqui e não sobra um episódio `pending` órfão (a semana
        # seguiria "ocupada" pelo UNIQUE, sem ninguém rodá-lo).
        deps = deps_factory()
        with session_factory() as session:
            episode = create_scheduled_episode(
                session, datetime.now(UTC), settings.schedule_timezone
            )
            episode_id = episode.id if episode is not None else None
        if episode_id is None:
            logger.info("episódio da semana já existe; nada a fazer")
            return
        status = run_episode(session_factory, episode_id, deps, settings.locks_dir)
        logger.info(
            "job semanal concluído", extra={"episode_id": episode_id, "status": status.value}
        )
    except EpisodeBusyError:
        logger.warning("episódio já está em execução; job semanal ignorado")
    except Exception:
        logger.exception("job semanal falhou")


def run_daily_collection(
    session_factory: sessionmaker, source_factory: Callable[[], NewsSource]
) -> None:
    """Coleta diária. Só precisa da fonte de notícias: não exige LLM nem chave do Gemini."""
    try:
        run_collection_job(session_factory, source_factory(), datetime.now(UTC))
    except Exception:
        logger.exception("job de coleta diária falhou")


def run_telegram_link(poller: TelegramLinkPoller) -> None:
    """Job de vínculo: nunca levanta (exceção vira log ERROR, sem derrubar o agendador)."""
    try:
        poller.poll()
    except Exception:
        logger.exception("job de vínculo do Telegram falhou")


def build_scheduler(
    settings: Settings,
    session_factory: sessionmaker,
    deps_factory: Callable[[], PipelineDeps],
    *,
    source_factory: Callable[[], NewsSource] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> BackgroundScheduler:
    """Monta (sem iniciar) o agendador com o job semanal e, se ligada, a coleta diária.

    `source_factory` monta só a fonte da coleta diária (padrão: a da `deps_factory`).
    `now` existe para os testes (relógio injetável).

    `deps_factory` é chamada a cada execução (e não na montagem): sem a chave do Gemini,
    por exemplo, a aplicação sobe e só o job reclama, no log.
    """
    scheduler = BackgroundScheduler(timezone=settings.schedule_timezone)
    scheduler.add_job(
        run_weekly_episode,
        CronTrigger(
            day_of_week=settings.schedule_day_of_week,
            hour=settings.schedule_hour,
            minute=settings.schedule_minute,
            timezone=settings.schedule_timezone,
        ),
        args=[settings, session_factory, deps_factory],
        id=WEEKLY_JOB_ID,
        # Atraso com o processo vivo: ainda roda se for de até 1 h (a recuperação após
        # reinício é `schedule_catch_up`).
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
        coalesce=True,  # disparos atrasados acumulados viram um só
        max_instances=1,
    )
    if settings.news_collect_enabled:
        scheduler.add_job(
            run_daily_collection,
            CronTrigger(
                hour=settings.news_collect_hour,
                minute=0,
                timezone=settings.schedule_timezone,
            ),
            args=[session_factory, source_factory or (lambda: deps_factory().news_source)],
            id=DAILY_JOB_ID,
            misfire_grace_time=MISFIRE_GRACE_SECONDS,
            coalesce=True,
            max_instances=1,
        )
    token = settings.telegram_bot_token
    if token is not None and token.get_secret_value():
        scheduler.add_job(
            run_telegram_link,
            IntervalTrigger(seconds=settings.telegram_poll_seconds),
            args=[TelegramLinkPoller(token, session_factory)],
            id=TELEGRAM_LINK_JOB_ID,
            coalesce=True,
            max_instances=1,  # um poll por vez: dois ao mesmo tempo reprocessariam updates
        )
    schedule_catch_up(scheduler, settings, session_factory, deps_factory, now())
    return scheduler


def schedule_catch_up(
    scheduler: BackgroundScheduler,
    settings: Settings,
    session_factory: sessionmaker,
    deps_factory: Callable[[], PipelineDeps],
    now: datetime,
) -> bool:
    """Recuperação na subida: se o horário do job semanal passou há no máximo 1 h (o
    servidor estava desligado), agenda uma execução única imediata.

    Os jobs ficam em memória e o APScheduler só calcula disparos FUTUROS ao iniciar; o
    `misfire_grace_time` não recupera um disparo perdido com o processo desligado. O
    `UNIQUE` de `period_key` impede duplicar: se o episódio da semana já existe, o job
    não faz nada. Devolve `True` se agendou.
    """
    weekly = scheduler.get_job(WEEKLY_JOB_ID)
    grace = timedelta(seconds=MISFIRE_GRACE_SECONDS)
    # Primeiro disparo a partir de `now - 1 h`: se ele já passou, foi perdido há <= 1 h.
    missed = weekly.trigger.get_next_fire_time(None, now - grace)
    if missed is None or missed > now:
        return False
    logger.warning(
        "disparo semanal perdido; executando agora", extra={"missed": missed.isoformat()}
    )
    scheduler.add_job(
        run_weekly_episode,
        DateTrigger(run_date=now, timezone=settings.schedule_timezone),
        args=[settings, session_factory, deps_factory],
        id=CATCH_UP_JOB_ID,
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
        max_instances=1,
        replace_existing=True,
    )
    return True
