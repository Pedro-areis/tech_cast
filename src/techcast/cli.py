"""Linha de comando (`uv run techcast ...`), com `argparse` da biblioteca padrão.

    techcast episode run [--manual [--days N]]   cria (ou reaproveita) o episódio e roda
    techcast episode retry <id>                  reprocessa um episódio `failed`
    techcast news collect                        coleta avulsa (o mesmo do job diário)

Saída: uma linha com o id e o status final. Código de saída: 0 `published`, 1 `failed`,
2 episódio ocupado (outra execução) ou inexistente.
"""

import argparse
import logging
import sys
from datetime import UTC, datetime

from sqlalchemy import select

from techcast.config import get_settings
from techcast.db.session import SessionLocal
from techcast.episodes.locks import EpisodeBusyError
from techcast.episodes.models import Episode, EpisodeStatus
from techcast.episodes.periods import scheduled_period
from techcast.episodes.pipeline import build_pipeline_deps, retry_and_run_episode, run_episode
from techcast.episodes.service import (
    EpisodeNotFoundError,
    create_manual_episode,
    create_scheduled_episode,
)
from techcast.episodes.state import InvalidTransitionError
from techcast.logging import configure_logging
from techcast.news.collect import run_collection_job
from techcast.news.factory import build_news_source

logger = logging.getLogger(__name__)

EXIT_OK, EXIT_FAILED, EXIT_BUSY = 0, 1, 2


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("precisa ser >= 1")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="techcast", description="TechCast: podcast semanal")
    commands = parser.add_subparsers(dest="command", required=True)

    episode = commands.add_parser("episode", help="episódios").add_subparsers(
        dest="action", required=True
    )
    run = episode.add_parser("run", help="cria o episódio e roda o pipeline")
    run.add_argument("--manual", action="store_true", help="episódio avulso, fora da semana ISO")
    run.add_argument(
        "--days", type=_positive_int, default=7, help="dias de notícias do episódio manual"
    )
    resume = episode.add_parser(
        "resume", help="retoma um episódio parado numa etapa (processo morto) ou pending"
    )
    resume.add_argument("episode_id", type=int)
    retry = episode.add_parser("retry", help="reprocessa um episódio com falha")
    retry.add_argument("episode_id", type=int)

    news = commands.add_parser("news", help="notícias").add_subparsers(dest="action", required=True)
    collect = news.add_parser("collect", help="coleta avulsa de notícias")
    collect.add_argument("--days", type=_positive_int, default=7)
    return parser


def _run(episode_id: int, settings, *, retry: bool = False) -> int:
    runner = retry_and_run_episode if retry else run_episode
    status = runner(SessionLocal, episode_id, build_pipeline_deps(settings), settings.locks_dir)
    print(f"episódio {episode_id}: {status.value}")
    return EXIT_OK if status is EpisodeStatus.PUBLISHED else EXIT_FAILED


def _episode_run(args: argparse.Namespace, settings) -> int:
    now = datetime.now(UTC)
    with SessionLocal() as session:
        if args.manual:
            episode = create_manual_episode(session, now, days=args.days)
        else:
            episode = create_scheduled_episode(session, now, settings.schedule_timezone)
            if episode is None:
                # A semana já tem episódio: roda o existente (no-op se já publicado).
                key = scheduled_period(now, settings.schedule_timezone)[2]
                episode = session.scalars(select(Episode).where(Episode.period_key == key)).one()
                logger.info("episódio da semana já existe", extra={"episode_id": episode.id})
        episode_id = episode.id
    return _run(episode_id, settings)


def _episode_retry(args: argparse.Namespace, settings) -> int:
    # Retry e execução na mesma trava: um clique duplo recebe "ocupado" (código 2).
    return _run(args.episode_id, settings, retry=True)


def _episode_resume(args: argparse.Namespace, settings) -> int:
    return _run(args.episode_id, settings)


def _news_collect(args: argparse.Namespace, settings) -> int:
    source = build_news_source(settings)
    result = run_collection_job(SessionLocal, source, datetime.now(UTC), days=args.days)
    print(f"coleta: {result.fetched} itens, {result.new} novos")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level, stream=sys.stderr)  # stdout: só o resultado
    try:
        if args.command == "news":
            return _news_collect(args, settings)
        if args.action == "run":
            return _episode_run(args, settings)
        if args.action == "resume":
            return _episode_resume(args, settings)
        return _episode_retry(args, settings)
    except EpisodeNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_BUSY
    except EpisodeBusyError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_BUSY
    except InvalidTransitionError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
