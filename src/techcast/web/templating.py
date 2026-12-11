from pathlib import Path
from urllib.parse import urlsplit

from fastapi.templating import Jinja2Templates

from techcast.episodes.models import EpisodeStage, EpisodeStatus

BASE = Path(__file__).parent
templates = Jinja2Templates(directory=BASE / "templates")  # autoescape ligado para .html

STATUS_LABELS = {
    EpisodeStatus.PENDING: "Na fila",
    EpisodeStatus.RESEARCHING: "Pesquisando notícias",
    EpisodeStatus.SCRIPTING: "Escrevendo o roteiro",
    EpisodeStatus.SYNTHESIZING: "Gerando o áudio",
    EpisodeStatus.DISTRIBUTING: "Distribuindo",
    EpisodeStatus.PUBLISHED: "Publicado",
    EpisodeStatus.FAILED: "Falhou",
}
STAGE_LABELS = {
    EpisodeStage.RESEARCHING: "pesquisa",
    EpisodeStage.SCRIPTING: "roteiro",
    EpisodeStage.SYNTHESIZING: "síntese de áudio",
    EpisodeStage.DISTRIBUTING: "distribuição",
}
RUNNING = {
    EpisodeStatus.PENDING,
    EpisodeStatus.RESEARCHING,
    EpisodeStatus.SCRIPTING,
    EpisodeStatus.SYNTHESIZING,
    EpisodeStatus.DISTRIBUTING,
}

templates.env.globals["status_label"] = lambda s: STATUS_LABELS.get(s, str(s))
templates.env.globals["stage_label"] = lambda s: STAGE_LABELS.get(s, "") if s else ""


def safe_url(url: str | None) -> str:
    """Só deixa passar http(s). `javascript:` e `data:` num `href` seriam XSS (o autoescape
    do Jinja2 não olha o esquema); qualquer outra coisa vira `#`."""
    if url and urlsplit(url.strip()).scheme.lower() in ("http", "https"):
        return url.strip()
    return "#"


templates.env.filters["safe_url"] = safe_url
