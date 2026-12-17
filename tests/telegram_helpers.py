"""Auxiliares dos testes do Telegram: um "servidor" falso sobre `httpx.MockTransport`."""

import json
import re
from urllib.parse import parse_qs

import httpx

TOKEN = "123456:SECRET-TOKEN-abc"
CHAT_ID = "987654321"


def request_params(request: httpx.Request) -> dict:
    """Parâmetros da chamada, venham na query, em JSON ou em formulário (urlencoded)."""
    params: dict = {k: v[0] for k, v in parse_qs(request.url.query.decode()).items()}
    content_type = request.headers.get("content-type", "")
    body = request.content
    if "json" in content_type and body:
        params.update(json.loads(body))
    elif "x-www-form-urlencoded" in content_type and body:
        params.update({k: v[0] for k, v in parse_qs(body.decode()).items()})
    return params


def multipart_fields(request: httpx.Request) -> dict[str, tuple[str | None, bytes]]:
    """Campos de um corpo multipart: nome -> (filename ou None, conteúdo em bytes)."""
    content_type = request.headers["content-type"]
    assert content_type.startswith("multipart/form-data"), content_type
    boundary = content_type.split("boundary=")[1].encode()
    fields = {}
    for part in request.content.split(b"--" + boundary):
        if b"\r\n\r\n" not in part:
            continue
        head, _, data = part.partition(b"\r\n\r\n")
        data = data.removesuffix(b"\r\n")
        name = re.search(rb'name="([^"]*)"', head)
        filename = re.search(rb'filename="([^"]*)"', head)
        if name:
            fields[name.group(1).decode()] = (
                filename.group(1).decode() if filename else None,
                data,
            )
    return fields


def method_of(request: httpx.Request) -> str:
    """`sendAudio`, `getUpdates`..., e confere que o token está na URL, como a API exige."""
    assert request.url.host == "api.telegram.org"
    match = re.fullmatch(rf"/bot{re.escape(TOKEN)}/(\w+)", request.url.path)
    assert match, request.url.path
    return match.group(1)


def update(update_id: int, text: str, chat_id: str | int = CHAT_ID) -> dict:
    return {
        "update_id": update_id,
        "message": {"message_id": update_id, "chat": {"id": int(chat_id)}, "text": text},
    }


class FakeTelegram:
    """Responde `getUpdates` (respeitando `offset`) e `sendMessage`, e guarda as chamadas."""

    def __init__(self, updates: list[dict] | None = None) -> None:
        self.updates = updates or []
        self.calls: list[tuple[str, dict]] = []

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def messages(self) -> list[dict]:
        return [p for m, p in self.calls if m == "sendMessage"]

    def _handle(self, request: httpx.Request) -> httpx.Response:
        method = method_of(request)
        params = request_params(request)
        self.calls.append((method, params))
        if method == "getUpdates":
            offset = int(params.get("offset", 0))
            return httpx.Response(
                200,
                json={"ok": True, "result": [u for u in self.updates if u["update_id"] >= offset]},
            )
        return httpx.Response(200, json={"ok": True, "result": {}})
