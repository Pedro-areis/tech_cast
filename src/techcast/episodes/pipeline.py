"""O pipeline: leva um episódio de `pending` a `published`, etapa por etapa (RF18 a RF20).

    pending -> researching -> scripting -> synthesizing -> distributing -> published

Cada etapa (`run_research`, `run_scripting`, `run_synthesis`, `run_distribution`) só altera
os objetos da sessão e não faz commit. Quem faz o commit é este módulo, antes e depois de
cada etapa, para o banco refletir sempre onde o episódio está: se o processo morrer no
meio, o episódio fica no status da etapa e `run_episode` retoma dela.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from techcast.audio.factory import build_tts_provider
from techcast.audio.stage import AudioOptions, run_synthesis
from techcast.audio.storage import AudioStorage, LocalAudioStorage
from techcast.audio.tts import TTSProvider
from techcast.config import Settings
from techcast.content.factory import build_llm_provider
from techcast.content.generation import GenerationOptions
from techcast.content.llm import LLMProvider
from techcast.content.stage import run_scripting
from techcast.distribution.base import Distributor
from techcast.distribution.factory import build_distributors
from techcast.distribution.stage import run_distribution
from techcast.episodes import state
from techcast.episodes.locks import episode_lock
from techcast.episodes.models import Episode, EpisodeStatus
from techcast.episodes.service import EpisodeNotFoundError, retry_episode
from techcast.logging import log_context
from techcast.news.factory import build_news_source
from techcast.news.sources import NewsSource
from techcast.news.stage import ResearchOptions, run_research

logger = logging.getLogger(__name__)

# Status que são etapas de trabalho, na ordem em que rodam.
STAGE_ORDER = (
    EpisodeStatus.RESEARCHING,
    EpisodeStatus.SCRIPTING,
    EpisodeStatus.SYNTHESIZING,
    EpisodeStatus.DISTRIBUTING,
)


@dataclass(frozen=True)
class PipelineDeps:
    """Tudo de que o pipeline precisa de fora: provedores (atrás de interfaces) e opções."""

    news_source: NewsSource
    llm: LLMProvider
    tts: TTSProvider
    storage: AudioStorage
    distributors: list[Distributor]
    research_options: ResearchOptions | None = None
    generation_options: GenerationOptions | None = None
    audio_options: AudioOptions | None = None


def build_pipeline_deps(settings: Settings) -> PipelineDeps:
    """Monta os provedores reais a partir das variáveis de ambiente."""
    return PipelineDeps(
        news_source=build_news_source(settings),
        llm=build_llm_provider(settings),
        tts=build_tts_provider(settings),
        storage=LocalAudioStorage(settings.audio_dir),
        distributors=build_distributors(settings),
        research_options=ResearchOptions.from_settings(settings),
        generation_options=GenerationOptions.from_settings(settings),
        audio_options=AudioOptions.from_settings(settings),
    )


def _stage_runner(status: EpisodeStatus, deps: PipelineDeps) -> Callable[[Episode], bool]:
    # As funções `run_*` são buscadas aqui, a cada chamada (e não numa tabela montada na
    # importação), para um teste poder substituí-las.
    if status is EpisodeStatus.RESEARCHING:
        return lambda ep: run_research(ep, deps.news_source, deps.research_options)
    if status is EpisodeStatus.SCRIPTING:
        return lambda ep: run_scripting(ep, deps.llm, deps.generation_options)
    if status is EpisodeStatus.SYNTHESIZING:
        return lambda ep: run_synthesis(ep, deps.tts, deps.storage, deps.audio_options)
    return lambda ep: run_distribution(ep, deps.distributors, deps.storage)


def run_episode(
    session_factory: sessionmaker, episode_id: int, deps: PipelineDeps, locks_dir: Path
) -> EpisodeStatus:
    """Roda o episódio da etapa em que ele está até `published` ou a primeira falha.

    - já travado por outra execução: `EpisodeBusyError`, sem mexer no banco;
    - `published`: não faz nada; `failed`: não roda (use `retry_and_run_episode`);
    - devolve o status final.
    """
    with episode_lock(locks_dir, episode_id):
        return _run_locked(session_factory, episode_id, deps)


def retry_and_run_episode(
    session_factory: sessionmaker, episode_id: int, deps: PipelineDeps, locks_dir: Path
) -> EpisodeStatus:
    """Reprocessa um episódio `failed` e o roda, tudo dentro da MESMA trava: um segundo
    pedido simultâneo (clique duplo, CLI + agendador) recebe `EpisodeBusyError` em vez de
    `InvalidTransitionError`. É o ponto de entrada para quem reprocessa (CLI, Fase 8)."""
    with episode_lock(locks_dir, episode_id):
        with session_factory() as session:
            retry_episode(session, episode_id)
        return _run_locked(session_factory, episode_id, deps)


def _run_locked(
    session_factory: sessionmaker, episode_id: int, deps: PipelineDeps
) -> EpisodeStatus:
    """O corpo de `run_episode`; quem chama já segura a trava do episódio."""
    with session_factory() as session:
        episode = session.get(Episode, episode_id)
        if episode is None:
            raise EpisodeNotFoundError(episode_id)
        if episode.status is EpisodeStatus.PENDING:
            state.start(episode)
            session.commit()
        while episode.status in STAGE_ORDER:
            stage = episode.status
            with log_context(episode_id=episode_id, stage=stage.value):
                if not _run_stage(session, episode, _stage_runner(stage, deps)):
                    break
        return episode.status


def _run_stage(session: Session, episode: Episode, runner: Callable[[Episode], bool]) -> bool:
    """Roda uma etapa com commit antes e depois. Devolve `False` se ela falhou."""
    try:
        session.commit()  # o status da etapa já está no banco antes de ela começar
        ok = runner(episode)
        session.commit()
        return ok
    except Exception as exc:
        # Rede de segurança: nenhuma exceção deixa o episódio preso num status de etapa.
        logger.exception("erro inesperado na etapa")
        session.rollback()  # descarta o que a etapa deixou pela metade
        session.refresh(episode)  # volta ao que está gravado: o status da etapa
        state.fail(episode, f"erro inesperado: {type(exc).__name__}: {exc}"[:500])
        session.commit()
        return False
