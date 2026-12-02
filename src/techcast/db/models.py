"""Importa todos os modelos para registrá-los no `Base.metadata`.

O SQLAlchemy só conhece uma tabela depois que o módulo do modelo é importado. O Alembic
(`--autogenerate`) e os testes (`create_all`) importam este arquivo para enxergar todas
as tabelas, sem depender de quem já importou o quê.
"""

from techcast.episodes.models import Delivery, Episode, EpisodeNewsItem, Story
from techcast.news.models import NewsItem
from techcast.users.models import User

__all__ = ["Delivery", "Episode", "EpisodeNewsItem", "NewsItem", "Story", "User"]
