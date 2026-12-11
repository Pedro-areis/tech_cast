"""Login do admin: senha única, sessão em cookie assinado (SessionMiddleware)."""

import secrets
import threading
import time
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request

from techcast.config import Settings, get_settings

LOGIN_PATH = "/admin/login"
SESSION_KEY = "admin"


def admin_enabled(settings: Settings) -> bool:
    return bool(
        settings.admin_password.get_secret_value() and settings.session_secret.get_secret_value()
    )


def require_admin_enabled(settings: Annotated[Settings, Depends(get_settings)]) -> None:
    """Sem senha ou segredo configurados o admin fica desligado (503), nunca aberto."""
    if not admin_enabled(settings):
        raise HTTPException(status_code=503, detail="Área do admin desligada: configure a senha.")


def require_admin(request: Request, _enabled: Annotated[None, Depends(require_admin_enabled)]):
    """Dependência das rotas do admin. Sem sessão válida, redireciona (303) para o login.

    Uma `HTTPException` com status 303 e o cabeçalho `Location` vira um redirecionamento;
    assim a checagem acontece antes do corpo da rota, que nem chega a rodar.
    """
    if request.session.get(SESSION_KEY) is not True:
        raise HTTPException(status_code=303, headers={"Location": LOGIN_PATH})


def password_matches(given: str, settings: Settings) -> bool:
    # compare_digest evita vazar, pelo tempo de resposta, quantos caracteres acertaram.
    expected = settings.admin_password.get_secret_value().encode()
    return secrets.compare_digest(given.encode(), expected)


def check_same_origin(request: Request) -> None:
    """Defesa em profundidade contra CSRF (além do cookie `SameSite=Lax`): num POST, se o
    navegador mandou `Origin` (ou `Referer`, na falta do `Origin`), o host dele tem de ser o
    da requisição; senão 403. Sem nenhum dos dois (cliente que não é navegador) passa."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not origin:
        return
    if urlsplit(origin).netloc.lower() != request.headers.get("host", "").lower():
        raise HTTPException(status_code=403, detail="Origem da requisição não permitida.")


class LoginLimiter:
    """Limite de falhas de login em memória (por processo, global: o admin é um só)."""

    def __init__(self, max_failures: int = 5, window_seconds: float = 300.0) -> None:
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: list[float] = []
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        self._failures = [t for t in self._failures if now - t < self.window]

    def blocked(self) -> bool:
        with self._lock:
            self._prune(time.monotonic())
            return len(self._failures) >= self.max_failures

    def record_failure(self) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(now)
            self._failures.append(now)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()
