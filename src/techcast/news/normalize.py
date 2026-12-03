"""Normalização dos campos de uma notícia (RF05).

Funções puras (sem rede, sem banco), para serem testadas isoladamente e reaproveitadas
por qualquer `NewsSource`:

- `canonical_url`: a mesma matéria com links diferentes (rastreio `utm_*`, `#comentarios`,
  host em maiúsculas) vira uma URL só. É ela que vai para `NewsItem.url` (única no banco)
  e que a deduplicação compara.
- `clean_text`: tira as tags HTML e as entidades (`&amp;`, `&#8217;`) e junta os espaços.
- `truncate`: corta o resumo num tamanho fixo, sem partir palavras.
- `struct_time_to_utc`: converte a data que o `feedparser` devolve em `datetime` com fuso.
"""

import calendar
import html
import re
import time
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Parâmetros de rastreio, que mudam o link sem mudar a matéria. `utm_*` cobre a
# maioria; os outros são os mais comuns de redes sociais e newsletters.
_TRACKING_PREFIXES = ("utm_",)
_TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "igshid", "ref", "source", "cmpid"}
_DEFAULT_PORTS = {"http": 80, "https": 443}

_TAG_RE = re.compile(r"<[^>]+>")
# Blocos cujo conteúdo não é texto da matéria e precisa sair junto com as tags.
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_SPACE_RE = re.compile(r"\s+")


def canonical_url(url: str) -> str:
    """Devolve a forma canônica do link: esquema e host em minúsculas, sem porta padrão,
    sem fragmento e sem parâmetros de rastreio; os parâmetros restantes ficam em ordem
    alfabética, para que `?a=1&b=2` e `?b=2&a=1` sejam a mesma URL.

    O caminho não muda (nem a barra final): em alguns sites `/noticia` e `/noticia/` são
    páginas diferentes, e errar para o lado de "não é duplicata" é mais seguro.
    """
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if parts.port and parts.port != _DEFAULT_PORTS.get(scheme):
        host = f"{host}:{parts.port}"
    query = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in _TRACKING_PARAMS and not key.lower().startswith(_TRACKING_PREFIXES)
    )
    return urlunsplit((scheme, host, parts.path or "/", urlencode(query), ""))


def clean_text(raw: str) -> str:
    """Converte um trecho HTML em texto simples, numa linha só."""
    text = _SCRIPT_STYLE_RE.sub(" ", raw)
    text = _TAG_RE.sub(" ", text)
    # `unescape` vem depois de tirar as tags: assim um `&lt;b&gt;` escrito no texto
    # vira "<b>" visível, e não é confundido com uma tag.
    text = html.unescape(text)
    return _SPACE_RE.sub(" ", text).strip()


def truncate(text: str, max_chars: int) -> str:
    """Corta `text` em até `max_chars` caracteres, no último espaço, e acrescenta "…".

    Se não houver espaço (uma palavra enorme), corta no limite mesmo.
    """
    if len(text) <= max_chars:
        return text
    cut = text[: max_chars - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:.-") + "…"


def struct_time_to_utc(value: time.struct_time) -> datetime:
    """Converte a data do `feedparser` em `datetime` em UTC, com fuso (`tzinfo=UTC`).

    O `feedparser` já converte as datas do feed (que vêm em qualquer fuso, como
    `-0300`) para UTC e as devolve como `time.struct_time`, uma tupla sem fuso.
    `calendar.timegm` lê essa tupla como UTC (ao contrário de `time.mktime`, que usaria
    o fuso da máquina).
    """
    return datetime.fromtimestamp(calendar.timegm(value), tz=UTC)
