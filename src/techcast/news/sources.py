"""Interface das fontes de notícias (ADR 0005).

`NewsSource` é uma classe base abstrata (ABC): o pipeline só conhece este contrato, e
cada fonte concreta (o `RssNewsSource` da Fase 3, um fake nos testes) herda dela. Se a
subclasse esquecer de implementar `fetch`, o Python recusa instanciá-la (`TypeError`).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CollectedNews:
    """Notícia como veio da fonte, já normalizada (RF05), mas ainda não salva no banco.

    É um dataclass, e não o modelo `NewsItem`, para que a fonte não dependa do
    SQLAlchemy nem de uma sessão aberta: quem grava no banco é o pipeline.
    `frozen=True` torna o objeto imutável, então ninguém o altera no caminho.
    """

    title: str
    url: str  # URL canônica
    source_name: str  # o veículo
    published_at: datetime  # em UTC
    summary: str


class NewsSource(ABC):
    @abstractmethod
    def fetch(self, start: datetime, end: datetime) -> list[CollectedNews]:
        """Devolve as notícias publicadas no intervalo `[start, end)` (RF04, RF06).

        Uma fonte que reúne vários feeds não deve falhar por causa de um feed fora do
        ar: ela registra o problema no log e devolve o que conseguiu coletar.
        """
