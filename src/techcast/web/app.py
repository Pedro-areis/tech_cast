import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from techcast.config import Settings, get_settings
from techcast.db.session import SessionLocal
from techcast.episodes.pipeline import build_pipeline_deps
from techcast.logging import configure_logging
from techcast.news.factory import build_news_source
from techcast.scheduler.jobs import build_scheduler
from techcast.web.auth import LoginLimiter
from techcast.web.feed import router as feed_router
from techcast.web.routes.admin import login_router
from techcast.web.routes.admin import router as admin_router
from techcast.web.routes.public import router as public_router
from techcast.web.templating import BASE

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Código que roda ao ligar (antes do `yield`) e ao desligar (depois) a app."""
    settings = get_settings()
    configure_logging(settings.log_level)
    scheduler = None
    if settings.scheduler_enabled:
        # O agendador é uma thread em segundo plano deste processo (por isso a app deve
        # rodar com um único worker do uvicorn: vários duplicariam os jobs).
        scheduler = build_scheduler(
            settings,
            SessionLocal,
            lambda: build_pipeline_deps(get_settings()),
            source_factory=lambda: build_news_source(get_settings()),
        )
        scheduler.start()
    logger.info("aplicação iniciada", extra={"scheduler": scheduler is not None})
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)  # não espera um job em andamento terminar
        logger.info("aplicação encerrada")


def create_app(settings: Settings) -> FastAPI:
    """Monta a aplicação (padrão "factory").

    O `SessionMiddleware` é fixado na construção e precisa do segredo já na hora, por isso
    a app é montada a partir das `settings` recebidas (os testes passam as suas). Com o
    segredo vazio o admin responde 503 (ver `web/auth.py`); o segredo aleatório abaixo só
    evita que o middleware quebre e nunca é usado para abrir uma sessão.
    """
    app = FastAPI(title="TechCast", lifespan=lifespan)
    app.state.login_limiter = LoginLimiter()
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret.get_secret_value() or secrets.token_urlsafe(32),
        max_age=settings.session_max_age,
        same_site="lax",  # o navegador não envia o cookie em POSTs vindos de outros sites
        https_only=settings.session_https_only,
    )
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    app.include_router(public_router)
    app.include_router(feed_router)
    app.include_router(login_router)
    app.include_router(admin_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app(get_settings())
