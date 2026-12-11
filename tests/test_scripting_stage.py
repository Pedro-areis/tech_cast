"""Etapa `scripting` (`content/stage.py`) com o banco em memória e o `FakeLLMProvider`."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from techcast.content.llm import LLMError
from techcast.content.stage import run_scripting
from techcast.episodes.models import (
    Episode,
    EpisodeNewsItem,
    EpisodeStage,
    EpisodeStatus,
    Story,
)
from techcast.episodes.state import InvalidTransitionError
from techcast.news.models import NewsItem
from tests.fakes import FakeLLMProvider
from tests.test_content_generation import OPTIONS, curation_json, script_json, words

TITLES = [
    ("Apple lança iPhone dobrável", "Tecnoblog"),
    ("iPhone Fold é oficial", "The Verge"),
    ("Falha crítica no OpenSSL", "BleepingComputer"),
    ("Oferta: fone com 50% off", "Canaltech"),
]


def make_episode(session: Session, status: EpisodeStatus = EpisodeStatus.SCRIPTING) -> Episode:
    """Episódio já pesquisado: 4 notícias vinculadas, sem pauta. As datas crescentes
    fazem a numeração local do prompt (1 a 4) seguir a ordem de `TITLES`."""
    episode = Episode(
        period_key="2026-W48",
        period_start=datetime(2026, 11, 23, tzinfo=UTC),
        period_end=datetime(2026, 11, 30, tzinfo=UTC),
        status=status,
    )
    for day, (title, source) in enumerate(TITLES, start=23):
        item = NewsItem(
            title=title,
            url=f"https://example.com/{day}",
            source_name=source,
            published_at=datetime(2026, 11, day, 12, tzinfo=UTC),
            summary=f"Resumo de {title}",
        )
        episode.news_links.append(EpisodeNewsItem(news_item=item))
    session.add(episode)
    session.commit()
    return episode


def reload(session: Session, episode: Episode) -> Episode:
    session.commit()
    session.expire_all()
    return session.get(Episode, episode.id)


def test_success_saves_script_stories_and_links(session: Session):
    episode = make_episode(session)
    llm = FakeLLMProvider([curation_json(), script_json()])

    assert run_scripting(episode, llm, OPTIONS) is True

    loaded = reload(session, episode)
    assert loaded.status is EpisodeStatus.SYNTHESIZING
    assert loaded.script["title"] == "Episódio"
    assert [s["story_numbers"] for s in loaded.script["sections"]] == [[], [1], [2], []]
    # Pautas na ordem de fala, cada uma com as suas notícias (rastreabilidade).
    assert [(s.position, s.title, s.category) for s in loaded.stories] == [
        (1, "Falha no OpenSSL", "seguranca"),
        (2, "iPhone dobrável", "mobile"),
    ]
    sources = {
        s.title: sorted(link.news_item.source_name for link in s.news_links) for s in loaded.stories
    }
    assert sources == {
        "Falha no OpenSSL": ["BleepingComputer"],
        "iPhone dobrável": ["Tecnoblog", "The Verge"],
    }
    # A oferta foi descartada pela curadoria: segue ligada ao episódio, sem pauta.
    unused = [link.news_item.title for link in loaded.news_links if link.story_id is None]
    assert unused == ["Oferta: fone com 50% off"]
    # A categoria da pauta também fica na notícia ("preenchida na curadoria").
    categories = {link.news_item.source_name: link.news_item.category for link in loaded.news_links}
    assert categories == {
        "Tecnoblog": "mobile",
        "The Verge": "mobile",
        "BleepingComputer": "seguranca",
        "Canaltech": None,
    }


def test_prompt_uses_episode_news_and_period(session: Session):
    episode = make_episode(session)
    llm = FakeLLMProvider([curation_json(), script_json()])

    run_scripting(episode, llm, OPTIONS)

    curation_prompt, script_prompt = llm.calls[0][0], llm.calls[1][0]
    assert "[3] (BleepingComputer, 2026-11-25) Falha crítica no OpenSSL" in curation_prompt
    assert "de 23 a 29 de novembro de 2026" in script_prompt


def test_invalid_responses_until_limit_mark_failed_in_scripting(session: Session):
    # Critério de aceite da Fase 4: resposta inválida dispara nova tentativa e, depois
    # do limite, o episódio fica `failed` em `scripting`.
    episode = make_episode(session)
    llm = FakeLLMProvider([curation_json(), "não é JSON", "{}", '{"title": "X", "sections": []}'])

    assert run_scripting(episode, llm, OPTIONS) is False

    assert len(llm.calls) == 4  # curadoria ok + 3 tentativas de roteiro
    loaded = reload(session, episode)
    assert loaded.status is EpisodeStatus.FAILED
    assert loaded.failed_stage is EpisodeStage.SCRIPTING
    assert loaded.error_message.startswith("ScriptGenerationError: roteiro: resposta inválida")
    # Nada do roteiro foi gravado: um roteiro sem fontes não segue para o TTS.
    assert loaded.script is None
    assert loaded.stories == []


def test_llm_failure_marks_failed(session: Session):
    episode = make_episode(session)
    llm = FakeLLMProvider([LLMError("Gemini sem resposta depois de 4 tentativas")])

    assert run_scripting(episode, llm, OPTIONS) is False

    loaded = reload(session, episode)
    assert loaded.failed_stage is EpisodeStage.SCRIPTING
    assert "LLMError: Gemini sem resposta" in loaded.error_message


def test_episode_without_news_fails(session: Session):
    episode = Episode(
        period_start=datetime(2026, 11, 23, tzinfo=UTC),
        period_end=datetime(2026, 11, 30, tzinfo=UTC),
        status=EpisodeStatus.SCRIPTING,
    )
    session.add(episode)
    session.commit()

    assert run_scripting(episode, FakeLLMProvider([]), OPTIONS) is False
    assert "nenhuma notícia" in episode.error_message


def test_reprocessing_replaces_previous_stories(session: Session):
    episode = make_episode(session)
    run_scripting(episode, FakeLLMProvider([curation_json(), script_json()]), OPTIONS)
    session.commit()

    # Volta para `scripting` (como num reprocessamento) e gera de novo, com outra pauta.
    episode.status = EpisodeStatus.SCRIPTING
    stories = [{"title": "Só o iPhone", "category": "mobile", "is_rumor": False, "item_ids": [2]}]
    sections = [
        {"kind": "opening", "heading": "Oi", "text": words(10)},
        {"kind": "story", "heading": "iPhone", "text": words(30), "story_numbers": [1]},
        {"kind": "closing", "heading": "Tchau", "text": words(10)},
    ]
    llm = FakeLLMProvider([curation_json(stories), script_json(sections, title="Novo")])
    assert run_scripting(episode, llm, OPTIONS) is True

    loaded = reload(session, episode)
    assert [s.title for s in loaded.stories] == ["Só o iPhone"]
    assert session.scalars(select(Story)).all() == loaded.stories  # as antigas foram apagadas
    linked = [link.news_item.title for link in loaded.news_links if link.story_id is not None]
    assert linked == ["iPhone Fold é oficial"]
    assert loaded.script["title"] == "Novo"


@pytest.mark.parametrize("status", [EpisodeStatus.RESEARCHING, EpisodeStatus.FAILED])
def test_refuses_episode_outside_scripting(session: Session, status: EpisodeStatus):
    episode = make_episode(session, status=EpisodeStatus.SCRIPTING)
    episode.status = status
    if status is EpisodeStatus.FAILED:
        episode.failed_stage = EpisodeStage.SCRIPTING

    with pytest.raises(InvalidTransitionError):
        run_scripting(episode, FakeLLMProvider([]), OPTIONS)
