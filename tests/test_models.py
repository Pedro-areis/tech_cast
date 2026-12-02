from datetime import UTC, datetime

from sqlalchemy.orm import Session

from techcast.episodes.models import (
    Delivery,
    DeliveryStatus,
    Episode,
    EpisodeNewsItem,
    EpisodeStatus,
    Story,
)
from techcast.news.models import NewsItem
from techcast.users.models import User


def test_episode_with_stories_sources_and_deliveries_round_trip(session: Session):
    user = User(name="Ana", email="ana@example.com")
    item = NewsItem(
        title="Lançamento X",
        url="https://example.com/x",
        source_name="Exemplo",
        published_at=datetime(2026, 11, 10, 12, 0, tzinfo=UTC),
    )
    episode = Episode(
        period_key="2026-W46",
        period_start=datetime(2026, 11, 9, tzinfo=UTC),
        period_end=datetime(2026, 11, 16, tzinfo=UTC),
        script={"sections": ["intro"]},
    )
    story = Story(position=1, title="Lançamento X", is_rumor=False)
    episode.stories.append(story)
    episode.news_links.append(EpisodeNewsItem(news_item=item, story=story))
    episode.deliveries.append(Delivery(user=user))
    session.add(episode)
    session.commit()
    session.expire_all()

    loaded = session.get(Episode, episode.id)
    assert loaded.status is EpisodeStatus.PENDING  # valor padrão
    assert loaded.script == {"sections": ["intro"]}
    assert [s.title for s in loaded.stories] == ["Lançamento X"]
    link = loaded.news_links[0]
    assert link.news_item.url == "https://example.com/x"  # rastreabilidade
    assert link.story.position == 1
    assert loaded.deliveries[0].status is DeliveryStatus.PENDING
    assert loaded.deliveries[0].user.email == "ana@example.com"
