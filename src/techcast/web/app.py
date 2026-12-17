import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from techcast.config import get_settings
from techcast.db.session import SessionLocal
from techcast.episodes.pipeline import build_pipeline_deps
from techcast.logging import configure_logging
from techcast.news.factory import build_news_source
from techcast.scheduler.jobs import build_scheduler
from techcast.web.feed import router as feed_router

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


app = FastAPI(title="TechCast", lifespan=lifespan)


app.include_router(feed_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
