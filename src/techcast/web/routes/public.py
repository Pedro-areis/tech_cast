"""Rotas públicas: cadastro e histórico de episódios. Nunca mostram dados pessoais."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from techcast.audio.storage import LocalAudioStorage
from techcast.config import Settings, get_settings
from techcast.db.session import get_session
from techcast.distribution.stage import episode_sources
from techcast.episodes.models import Episode, EpisodeStatus
from techcast.users.service import SignupError, register_user
from techcast.web.feed import get_storage
from techcast.web.templating import templates

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request, "home.html")


# Os campos do formulário são opcionais aqui de propósito: campo ausente cai na nossa
# validação (422 com mensagem em português) em vez do 422 em JSON do FastAPI.
@router.post("/signup", response_class=HTMLResponse)
def signup(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    name: Annotated[str | None, Form()] = None,
    email: Annotated[str | None, Form()] = None,
):
    """Devolve um fragmento HTML (o HTMX o coloca na página); sem `<html>`."""
    bot = settings.telegram_bot_username.strip().lstrip("@")
    if not bot:
        return templates.TemplateResponse(
            request,
            "_signup_result.html",
            {"errors": ["O cadastro está temporariamente indisponível."]},
            status_code=503,
        )
    try:
        user = register_user(session, name, email)
    except SignupError as exc:
        return templates.TemplateResponse(
            request, "_signup_result.html", {"errors": exc.messages}, status_code=422
        )
    logger.info("usuário cadastrado", extra={"user_id": user.id})  # só o id, nunca e-mail
    link = f"https://t.me/{bot}?start={user.link_token}"
    return templates.TemplateResponse(request, "_signup_result.html", {"link": link})


def _audio_exists(storage: LocalAudioStorage, key: str) -> bool:
    """Só mostra o player se o MP3 existe; key inválida (ex.: caminho completo) não passa."""
    try:
        return storage.exists(key)
    except (OSError, ValueError):
        return False


@router.get("/episodios", response_class=HTMLResponse)
def episodes(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    storage: Annotated[LocalAudioStorage, Depends(get_storage)],
):
    published = session.scalars(
        select(Episode)
        .where(Episode.status == EpisodeStatus.PUBLISHED, Episode.audio_path.is_not(None))
        .order_by(Episode.updated_at.desc(), Episode.id.desc())
    ).all()
    items = [
        {
            "episode": ep,
            "title": (ep.script or {}).get("title") or f"Episódio {ep.id}",
            "sources": episode_sources(ep),
        }
        for ep in published
        if _audio_exists(storage, ep.audio_path)
    ]
    return templates.TemplateResponse(request, "episodes.html", {"items": items})
