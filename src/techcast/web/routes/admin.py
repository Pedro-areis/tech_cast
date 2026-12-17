"""Rotas do admin: login, lista, detalhe, reprocessar e episódio manual."""

import logging
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from techcast.config import Settings, get_settings
from techcast.db.session import get_session
from techcast.distribution.stage import episode_sources
from techcast.episodes.locks import EpisodeBusyError, episode_lock
from techcast.episodes.models import Episode, EpisodeStatus
from techcast.episodes.pipeline import PipelineDeps, retry_and_run_episode, run_episode
from techcast.episodes.service import create_manual_episode
from techcast.web.auth import (
    LOGIN_PATH,
    SESSION_KEY,
    check_same_origin,
    password_matches,
    require_admin,
    require_admin_enabled,
)
from techcast.web.deps import get_pipeline_deps, get_session_factory
from techcast.web.templating import RUNNING, templates

logger = logging.getLogger(__name__)

# Rotas de login: públicas, mas desligadas (503) se o admin não está configurado.
login_router = APIRouter(
    prefix="/admin", dependencies=[Depends(require_admin_enabled), Depends(check_same_origin)]
)
# Demais rotas: `dependencies=` roda `require_admin` antes de cada rota do grupo.
router = APIRouter(
    prefix="/admin", dependencies=[Depends(require_admin), Depends(check_same_origin)]
)


@login_router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html")


@login_router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    password: Annotated[str, Form()] = "",
):
    limiter = request.app.state.login_limiter
    if limiter.blocked():
        return templates.TemplateResponse(
            request, "login.html", {"error": "Muitas tentativas. Aguarde alguns minutos."}, 429
        )
    if not password_matches(password, settings):
        limiter.record_failure()
        return templates.TemplateResponse(
            request, "login.html", {"error": "Senha incorreta."}, status_code=401
        )
    limiter.reset()
    request.session.clear()
    request.session[SESSION_KEY] = True
    return RedirectResponse("/admin", status_code=303)


@login_router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(LOGIN_PATH, status_code=303)


def _list_context(session: Session) -> dict:
    episodes = session.scalars(select(Episode).order_by(Episode.id.desc())).all()
    return {"episodes": episodes, "running": any(e.status in RUNNING for e in episodes)}


@router.get("", response_class=HTMLResponse)
def admin_home(request: Request, session: Annotated[Session, Depends(get_session)]):
    return templates.TemplateResponse(request, "admin_list.html", _list_context(session))


@router.get("/lista", response_class=HTMLResponse)
def admin_list_fragment(request: Request, session: Annotated[Session, Depends(get_session)]):
    """Fragmento que o HTMX recarrega a cada 5 s enquanto há episódio em execução."""
    return templates.TemplateResponse(request, "_admin_list.html", _list_context(session))


@router.get("/episodios/{episode_id}", response_class=HTMLResponse)
def admin_detail(
    request: Request, episode_id: int, session: Annotated[Session, Depends(get_session)]
):
    episode = session.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="Episódio não encontrado")
    return templates.TemplateResponse(
        request,
        "admin_detail.html",
        {
            "episode": episode,
            "script": episode.script or {},
            "sources": episode_sources(episode),
            "deliveries": sorted(episode.deliveries, key=lambda d: d.id),
        },
    )


def _busy(request: Request, message: str) -> HTMLResponse:
    return templates.TemplateResponse(request, "admin_message.html", {"message": message}, 409)


def _is_locked(locks_dir: str, episode_id: int) -> bool:
    """Confere se outra execução segura a trava do episódio (e a solta em seguida)."""
    try:
        with episode_lock(Path(locks_dir), episode_id):
            return False
    except EpisodeBusyError:
        return True


# Funções `def` comuns: o `BackgroundTasks` as roda numa thread do pool depois de enviar a
# resposta, então o pipeline (bloqueante) nunca roda dentro de `async def` (ADR 0005).
def _retry_in_background(
    session_factory: sessionmaker, episode_id: int, deps: PipelineDeps, locks_dir: Path
) -> None:
    try:
        retry_and_run_episode(session_factory, episode_id, deps, locks_dir)
    except EpisodeBusyError:
        logger.warning(
            "episódio já em execução; tarefa descartada", extra={"episode_id": episode_id}
        )
    except Exception:
        logger.exception("falha ao reprocessar", extra={"episode_id": episode_id})


def _run_in_background(
    session_factory: sessionmaker, episode_id: int, deps: PipelineDeps, locks_dir: Path
) -> None:
    try:
        run_episode(session_factory, episode_id, deps, locks_dir)
    except EpisodeBusyError:
        logger.warning(
            "episódio já em execução; tarefa descartada", extra={"episode_id": episode_id}
        )
    except Exception:
        logger.exception("falha ao rodar o episódio", extra={"episode_id": episode_id})


@router.post("/episodios/{episode_id}/retry")
def retry(
    request: Request,
    episode_id: int,
    background: BackgroundTasks,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    deps: Annotated[PipelineDeps, Depends(get_pipeline_deps)],
    session_factory: Annotated[sessionmaker, Depends(get_session_factory)],
):
    episode = session.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="Episódio não encontrado")
    if _is_locked(settings.locks_dir, episode_id):
        return _busy(request, "Episódio já em execução. Aguarde o término.")
    if episode.status is not EpisodeStatus.FAILED:
        return _busy(request, "Só episódios com falha podem ser reprocessados.")
    background.add_task(
        _retry_in_background, session_factory, episode_id, deps, Path(settings.locks_dir)
    )
    return RedirectResponse(f"/admin/episodios/{episode_id}", status_code=303)


# Clique duplo em "gerar episódio manual": a checagem e a criação ficam sob a mesma trava,
# senão duas requisições quase simultâneas passariam pela checagem e criariam dois episódios.
# Basta uma trava de thread porque o servidor roda com um processo só (decisão 46).
_manual_episode_lock = threading.Lock()


@router.post("/episodios")
def create_manual(
    request: Request,
    background: BackgroundTasks,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    deps: Annotated[PipelineDeps, Depends(get_pipeline_deps)],
    session_factory: Annotated[sessionmaker, Depends(get_session_factory)],
):
    with _manual_episode_lock:
        running_manual = session.scalar(
            select(Episode.id)
            .where(Episode.period_key.is_(None), Episode.status.in_(RUNNING))
            .limit(1)
        )
        if running_manual is not None:
            return _busy(request, "Já há um episódio em execução.")
        episode = create_manual_episode(session, datetime.now(UTC))
    background.add_task(
        _run_in_background, session_factory, episode.id, deps, Path(settings.locks_dir)
    )
    return RedirectResponse(f"/admin/episodios/{episode.id}", status_code=303)
