from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from techcast.episodes import state
from techcast.episodes.models import Episode, EpisodeStage, EpisodeStatus

S = EpisodeStatus


def make_episode(status: EpisodeStatus = S.PENDING, **kwargs) -> Episode:
    return Episode(
        status=status,
        period_start=datetime(2026, 11, 9, tzinfo=UTC),
        period_end=datetime(2026, 11, 16, tzinfo=UTC),
        **kwargs,
    )


def test_new_episode_starts_pending_in_memory():
    assert Episode().status is S.PENDING


def test_happy_path_goes_from_pending_to_published():
    episode = make_episode()
    state.start(episode)
    seen = [episode.status]
    while episode.status is not S.PUBLISHED:
        state.advance(episode)
        seen.append(episode.status)
    assert seen == [S.RESEARCHING, S.SCRIPTING, S.SYNTHESIZING, S.DISTRIBUTING, S.PUBLISHED]
    assert episode.failed_stage is None
    assert episode.error_message is None


@pytest.mark.parametrize("stage", list(EpisodeStage))
def test_fail_records_stage_and_error(stage: EpisodeStage):
    episode = make_episode(S(stage.value))
    state.fail(episode, "TimeoutError: Gemini 503")
    assert episode.status is S.FAILED
    assert episode.failed_stage is stage
    assert episode.error_message == "TimeoutError: Gemini 503"


@pytest.mark.parametrize("stage", list(EpisodeStage))
def test_retry_resumes_from_failed_stage_and_clears_error(stage: EpisodeStage):
    episode = make_episode(S(stage.value))
    state.fail(episode, "erro")
    state.retry(episode)
    assert episode.status is S(stage.value)
    assert episode.failed_stage is None
    assert episode.error_message is None


@pytest.mark.parametrize(
    ("status", "operation"),
    [
        # `start` só vale em pending.
        *[(s, state.start) for s in S if s is not S.PENDING],
        # `advance` só vale numa etapa: pending→published direto é a transição inválida
        # citada no aceite da fase.
        (S.PENDING, state.advance),
        (S.FAILED, state.advance),
        (S.PUBLISHED, state.advance),
        # Só etapas falham.
        (S.PENDING, lambda e: state.fail(e, "erro")),
        (S.FAILED, lambda e: state.fail(e, "erro")),
        (S.PUBLISHED, lambda e: state.fail(e, "erro")),
        # Só episódio em failed é reprocessado.
        *[(s, state.retry) for s in S if s is not S.FAILED],
    ],
)
def test_invalid_transition_is_rejected_without_changes(status, operation):
    episode = make_episode(status)
    if status is S.FAILED:
        episode.failed_stage = EpisodeStage.SCRIPTING
        episode.error_message = "erro anterior"
    before = (episode.status, episode.failed_stage, episode.error_message)

    with pytest.raises(state.InvalidTransitionError):
        operation(episode)

    assert (episode.status, episode.failed_stage, episode.error_message) == before


def test_transition_table_matches_rf19():
    t = state.ALLOWED_TRANSITIONS
    assert t[S.PENDING] == {S.RESEARCHING}
    assert t[S.RESEARCHING] == {S.SCRIPTING, S.FAILED}
    assert t[S.DISTRIBUTING] == {S.PUBLISHED, S.FAILED}
    assert t[S.FAILED] == {S.RESEARCHING, S.SCRIPTING, S.SYNTHESIZING, S.DISTRIBUTING}
    assert t[S.PUBLISHED] == frozenset()


def test_failed_and_retried_episode_round_trips_through_db(session: Session):
    episode = make_episode(S.SYNTHESIZING)
    state.fail(episode, "edge-tts fora do ar")
    session.add(episode)
    session.commit()
    session.expire_all()

    loaded = session.get(Episode, episode.id)
    assert loaded.status is S.FAILED
    assert loaded.failed_stage is EpisodeStage.SYNTHESIZING

    state.retry(loaded)
    session.commit()
    session.expire_all()
    assert session.get(Episode, episode.id).status is S.SYNTHESIZING


@pytest.mark.parametrize(
    ("status", "failed_stage"),
    [
        (S.FAILED, None),  # falha sem etapa
        (S.SCRIPTING, EpisodeStage.SCRIPTING),  # etapa preenchida fora de failed
    ],
)
def test_db_rejects_incoherent_failed_stage(session: Session, status, failed_stage):
    # Escrita direta, sem passar pela máquina de estados: a CHECK do banco barra.
    session.add(make_episode(status, failed_stage=failed_stage))
    with pytest.raises(IntegrityError, match="ck_episodes_failed_stage_iff_failed"):
        session.commit()
