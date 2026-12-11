"""Monta a fonte de notícias a partir da configuração (sem LLM, TTS nem chaves)."""

from techcast.config import Settings
from techcast.news.rss import RssNewsSource
from techcast.news.sources import NewsSource


def build_news_source(settings: Settings) -> NewsSource:
    return RssNewsSource.from_settings(settings)
