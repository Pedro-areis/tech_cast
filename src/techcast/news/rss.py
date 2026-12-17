"""Fonte de notícias por feeds RSS/Atom (RF04 a RF08, ADR 0003).

Fluxo de `RssNewsSource.fetch(start, end)`:

1. Para cada feed da lista, baixa o XML com `httpx` (com timeout e `User-Agent`).
2. Interpreta o XML com o `feedparser`, que entende RSS 0.9x/1.0/2.0 e Atom e devolve
   tudo num formato só (`entry.title`, `entry.link`, `entry.published_parsed`...).
3. Normaliza cada item (`normalize.py`) e descarta os sem data ou fora do período.
4. Junta os itens de todos os feeds e remove as duplicatas (`dedup.py`).

Por que baixar com `httpx` em vez de deixar o `feedparser` baixar sozinho: o `httpx`
dá controle de timeout e de redirecionamento, erros de rede claros (`httpx.HTTPError`)
e, nos testes, aceita um transporte falso (`httpx.MockTransport`) que devolve os
fixtures gravados sem tocar na rede.

Um feed fora do ar, com XML inválido ou que levante qualquer erro inesperado só gera
um aviso no log: a coleta continua com os outros (tolerância a falhas da Fase 3).
"""

import logging
import time
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Self
from urllib.parse import urlsplit

import feedparser
import httpx

from techcast.config import Settings
from techcast.news.dedup import deduplicate
from techcast.news.normalize import canonical_url, clean_text, struct_time_to_utc, truncate
from techcast.news.sources import CollectedNews, NewsSource

logger = logging.getLogger(__name__)

# Identifica o robô para os sites, sem dados pessoais. Alguns servidores recusam
# pedidos sem `User-Agent` ou com o padrão das bibliotecas.
USER_AGENT = "TechCast/0.1 (podcast semanal de noticias de tecnologia)"
_LOG_STAGE = "research"


@dataclass(frozen=True)
class FeedConfig:
    """Um feed da lista configurável (`config/feeds.toml`)."""

    name: str  # o veículo, como aparece no roteiro
    url: str
    lang: str = ""


def load_feeds(path: str | Path) -> list[FeedConfig]:
    """Lê a lista de feeds de um arquivo TOML com uma tabela `[[feed]]` por feed.

    Aqui, ao contrário da coleta, um erro levanta exceção: arquivo ausente, TOML
    inválido, campo faltando ou nome repetido são erros de configuração, e é melhor
    falhar logo do que gerar um episódio sem parte das fontes.
    """
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    entries = data.get("feed")
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"{path}: nenhum [[feed]] encontrado")
    feeds: list[FeedConfig] = []
    for index, entry in enumerate(entries, start=1):
        name, url = entry.get("name"), entry.get("url")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{path}: o feed nº {index} não tem 'name'")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise ValueError(f"{path}: o feed '{name}' não tem uma 'url' http(s)")
        feeds.append(FeedConfig(name=name.strip(), url=url.strip(), lang=entry.get("lang", "")))
    names = [feed.name for feed in feeds]
    duplicated = sorted({name for name in names if names.count(name) > 1})
    if duplicated:
        raise ValueError(f"{path}: feeds com nome repetido: {', '.join(duplicated)}")
    return feeds


class RssNewsSource(NewsSource):
    def __init__(
        self,
        feeds: list[FeedConfig],
        *,
        summary_max_chars: int = 500,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """`transport` existe para os testes: com um `httpx.MockTransport`, os pedidos
        são respondidos por uma função local em vez de ir à internet."""
        self.feeds = feeds
        self.summary_max_chars = summary_max_chars
        self.timeout = timeout
        self.transport = transport

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        """Monta a fonte com a lista e os limites lidos das variáveis de ambiente."""
        return cls(
            load_feeds(settings.news_feeds_file),
            summary_max_chars=settings.news_summary_max_chars,
            timeout=settings.news_fetch_timeout,
        )

    def fetch(self, start: datetime, end: datetime) -> list[CollectedNews]:
        if start.tzinfo is None or end.tzinfo is None:
            # Comparar datas com e sem fuso levanta `TypeError` no meio da coleta;
            # melhor recusar logo, com uma mensagem clara.
            raise ValueError("start e end precisam ter fuso horário (use UTC)")
        collected: list[CollectedNews] = []
        failed: list[str] = []
        with httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=self.timeout,
            follow_redirects=True,
            transport=self.transport,
        ) as client:
            for feed in self.feeds:
                try:
                    collected.extend(self._fetch_feed(client, feed, start, end))
                except Exception as exc:  # qualquer erro: um feed não derruba a coleta
                    failed.append(feed.name)
                    logger.warning(
                        "feed ignorado",
                        extra={
                            "stage": _LOG_STAGE,
                            "feed": feed.name,
                            "error_type": type(exc).__name__,
                            "error": str(exc)[:300],
                        },
                    )
        result = deduplicate(collected)
        logger.info(
            "coleta concluída",
            extra={
                "stage": _LOG_STAGE,
                "feeds_total": len(self.feeds),
                "feeds_failed": failed,
                "items_in_period": len(collected),
                "items_after_dedup": len(result),
            },
        )
        return result

    def _fetch_feed(
        self, client: httpx.Client, feed: FeedConfig, start: datetime, end: datetime
    ) -> list[CollectedNews]:
        response = client.get(feed.url)
        response.raise_for_status()  # 4xx/5xx viram `httpx.HTTPStatusError`
        parsed = feedparser.parse(response.content)
        # `bozo` indica XML malformado. O `feedparser` ainda tenta aproveitar o que der;
        # só é falha se nada foi aproveitado.
        if parsed.bozo and not parsed.entries:
            raise ValueError(f"feed inválido: {type(parsed.bozo_exception).__name__}")

        items: list[CollectedNews] = []
        without_date = out_of_period = incomplete = 0
        for entry in parsed.entries:
            title = clean_text(entry.get("title", ""))
            link = entry.get("link", "")
            if not title or not link:
                incomplete += 1
                continue
            if urlsplit(link.strip()).scheme.lower() not in ("http", "https"):
                # `javascript:` e `data:` virariam XSS no `href` da página; só http(s) entra.
                logger.warning("link com esquema não http(s) descartado", extra={"feed": feed.name})
                incomplete += 1
                continue
            published = _entry_date(entry)
            if published is None:
                without_date += 1  # RF06: sem data não dá para saber se está no período
                continue
            if not start <= published < end:
                out_of_period += 1
                continue
            items.append(
                CollectedNews(
                    title=title,
                    url=canonical_url(link),
                    source_name=feed.name,
                    published_at=published,
                    summary=truncate(clean_text(_entry_summary(entry)), self.summary_max_chars),
                )
            )
        logger.info(
            "feed coletado",
            extra={
                "stage": _LOG_STAGE,
                "feed": feed.name,
                "entries": len(parsed.entries),
                "kept": len(items),
                "without_date": without_date,
                "out_of_period": out_of_period,
                "incomplete": incomplete,
            },
        )
        return items


def _entry_date(entry: Any) -> datetime | None:
    """Data de publicação; se o feed não tiver, a de atualização (comum no Atom)."""
    value: time.struct_time | None = entry.get("published_parsed") or entry.get("updated_parsed")
    return struct_time_to_utc(value) if value else None


def _entry_summary(entry: Any) -> str:
    """O resumo do item; sem ele, o conteúdo completo (que será cortado depois)."""
    summary = entry.get("summary", "")
    if summary:
        return summary
    content = entry.get("content") or []
    return content[0].get("value", "") if content else ""
