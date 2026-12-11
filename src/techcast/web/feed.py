"""Feed RSS do podcast e arquivos de áudio (RF26, ADR 0009).

O Spotify (e qualquer app de podcast) "puxa" o feed: é uma rota pública, sem usuário.
"""

import re
import xml.etree.ElementTree as ET
from datetime import UTC
from email.utils import format_datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from techcast.audio.storage import LocalAudioStorage
from techcast.config import Settings, get_settings
from techcast.content.schemas import Script
from techcast.db.session import get_session
from techcast.distribution.stage import episode_sources
from techcast.episodes.models import Episode, EpisodeStatus

# Um `APIRouter` agrupa rotas num módulo; `app.include_router` as registra na aplicação.
router = APIRouter()

ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"
# Registrar o prefixo faz o ElementTree escrever `itunes:` em vez de `ns0:`.
ET.register_namespace("itunes", ITUNES_NS)


def _itunes(tag: str) -> str:
    return f"{{{ITUNES_NS}}}{tag}"  # notação de Clark: {namespace}nome


def get_storage(settings: Annotated[Settings, Depends(get_settings)]) -> LocalAudioStorage:
    return LocalAudioStorage(settings.audio_dir)


# Caracteres que o XML 1.0 não admite (controles, exceto tab/LF/CR, e surrogates soltos).
_INVALID_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _text(parent: ET.Element, tag: str, text: str, **attrs: str) -> ET.Element:
    element = ET.SubElement(parent, tag, attrs)
    element.text = _INVALID_XML.sub("", text)
    return element


@router.api_route("/feed.xml", methods=["GET", "HEAD"])
def feed(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    storage: Annotated[LocalAudioStorage, Depends(get_storage)],
) -> Response:
    base_url = settings.public_base_url.strip().rstrip("/")
    if not base_url:
        return Response(
            "PUBLIC_BASE_URL não está configurada: o feed precisa da URL pública do servidor.",
            status_code=503,
            media_type="text/plain; charset=utf-8",
        )

    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    _text(channel, "title", settings.podcast_title)
    _text(channel, "link", base_url)
    _text(channel, "description", settings.podcast_description)
    _text(channel, "language", "pt-br")
    _text(channel, _itunes("author"), settings.podcast_owner_name or settings.podcast_title)
    if settings.podcast_image_url:
        ET.SubElement(channel, _itunes("image"), {"href": settings.podcast_image_url})
    owner = ET.SubElement(channel, _itunes("owner"))
    _text(owner, _itunes("name"), settings.podcast_owner_name)
    _text(owner, _itunes("email"), settings.podcast_owner_email)
    ET.SubElement(channel, _itunes("category"), {"text": "Technology"})
    _text(channel, _itunes("explicit"), "false")
    _text(channel, _itunes("type"), "episodic")

    episodes = session.scalars(
        select(Episode)
        .where(Episode.status == EpisodeStatus.PUBLISHED, Episode.audio_path.is_not(None))
        .order_by(Episode.updated_at.desc(), Episode.id.desc())
    )
    for episode in episodes:
        try:
            size = storage.size(episode.audio_path)
        except (OSError, ValueError):
            continue  # arquivo sumiu: um item quebrado invalidaria o feed todo
        item = ET.SubElement(channel, "item")
        _text(item, "title", Script.model_validate(episode.script).title)
        sources = "\n".join(f"{s.source_name}: {s.title}" for s in episode_sources(episode))
        _text(item, "description", f"Fontes:\n{sources}" if sources else "Fontes: veja o roteiro.")
        _text(item, "guid", f"techcast-episode-{episode.id}", isPermaLink="false")
        published = episode.updated_at
        if published.tzinfo is None:  # o SQLite devolve datas sem fuso
            published = published.replace(tzinfo=UTC)
        _text(item, "pubDate", format_datetime(published))
        ET.SubElement(
            item,
            "enclosure",
            {
                "url": f"{base_url}/audio/{episode.audio_path}",
                "length": str(size),
                "type": "audio/mpeg",
            },
        )
        # MP3 de bitrate constante: duração = bits / bits por segundo.
        seconds = round(size * 8 / (settings.audio_bitrate_kbps * 1000))
        _text(item, _itunes("duration"), str(seconds))

    body = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    media_type = "application/rss+xml; charset=utf-8"
    if request.method == "HEAD":  # só cabeçalhos, com o tamanho que o GET teria
        return Response(headers={"content-length": str(len(body))}, media_type=media_type)
    return Response(body, media_type=media_type)


@router.api_route("/audio/{key}", methods=["GET", "HEAD"])
def audio(key: str, storage: Annotated[LocalAudioStorage, Depends(get_storage)]) -> FileResponse:
    if not key.endswith(".mp3"):  # recusa também os `.tmp` de gravação em andamento
        raise HTTPException(status_code=404, detail="áudio não encontrado")
    try:
        path: Path = storage.path(key)
    except ValueError:
        raise HTTPException(status_code=404, detail="áudio não encontrado") from None
    if not path.is_file():
        raise HTTPException(status_code=404, detail="áudio não encontrado")
    # `FileResponse` lê o arquivo em blocos e trata o cabeçalho `Range` (206).
    return FileResponse(path, media_type="audio/mpeg")
