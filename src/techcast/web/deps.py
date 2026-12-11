"""Dependências das rotas que disparam o pipeline em segundo plano.

Ficam separadas para os testes as substituírem (`app.dependency_overrides`) por fakes.
"""

from sqlalchemy.orm import sessionmaker

from techcast.config import get_settings
from techcast.db.session import SessionLocal
from techcast.episodes.pipeline import PipelineDeps, build_pipeline_deps


def get_pipeline_deps() -> PipelineDeps:
    """Provedores reais (LLM, TTS...). Só é chamada nas rotas que rodam o pipeline."""
    return build_pipeline_deps(get_settings())


def get_session_factory() -> sessionmaker:
    """O pipeline em segundo plano abre as próprias sessões: a da requisição já terá fechado."""
    return SessionLocal
