"""Asks an AI service that speaks the chat protocol of OpenAI, as most services and local servers do.

Only the standard library is used, so there is nothing to install. The key is sent to the address in the
settings and nowhere else: redirections are refused, and plain http is allowed for this computer only.
"""

from __future__ import annotations

import base64
import email.utils
import http.client
import io
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from .. import __version__
from ..model import Pixels
from .model import ReadError

log = logging.getLogger("receiptscan")

TRY_AGAIN = {408, 429, 500, 502, 503, 504}
"""Answers of a busy service."""
LONGEST_ANSWER = 20_000_000
"""Bytes. More than any answer about a receipt."""


@dataclass(frozen=True)
class Answer:
    """What a model wrote."""

    text: str
    complete: bool
    """False if it reached the limit of its length."""
    usage: dict[str, int]
    """Tokens in and out."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: Any, **__: Any) -> None:
        """Another address must not get the key; the redirection becomes an error."""


def read_key(path: Path) -> str:
    """The key in a file. Raises ReadError if there is none; the message never holds the content."""
    if path == Path():
        return ""
    try:
        key = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError) as error:
        reason = error.strerror if isinstance(error, OSError) else "not plain text"
        raise ReadError(f"cannot read the key in {path}: {reason}") from None
    if not key or not key.isprintable() or " " in key:
        raise ReadError(f"{path} must hold the key and nothing else")
    return key


def encode_image(image: Pixels, quality: int) -> str:
    """An image as a data URL."""
    buffer = io.BytesIO()
    Image.fromarray(image).save(buffer, "JPEG", quality=quality, subsampling=0)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


class Service:
    """One AI service."""

    def __init__(self, url: str, key: str, timeout: float, attempts: int, pause: float = 2.0) -> None:
        """``url`` is the part before ``/chat/completions``, ``timeout`` is for all attempts together.

        Raises ReadError if the address cannot be used.
        """
        parts = urllib.parse.urlsplit(url)
        local = parts.hostname in ("localhost", "127.0.0.1", "::1")
        if not parts.hostname or not (parts.scheme == "https" or (parts.scheme == "http" and local)):
            raise ReadError(f"ai.url: {url!r} must start with https:// (http:// is for this computer only)")
        self._url = url.rstrip("/")
        self._key, self._timeout, self._attempts, self._pause = key, timeout, attempts, pause
        self._opener = urllib.request.build_opener(_NoRedirect)

    def ask(
        self,
        model: str,
        question: str,
        images: Sequence[str],
        schema: Mapping[str, Any],
        *,
        effort: str = "",
        max_tokens: int = 8000,
    ) -> Answer:
        """Asks a model a question about images (data URLs) and wants JSON that fits a schema.

        ``effort`` is how much the model shall think first, if it knows that setting.
        Raises ReadError if there is no answer after all attempts.
        """
        content: list[dict[str, Any]] = [{"type": "image_url", "image_url": {"url": image}} for image in images]
        content.append({"type": "text", "text": question})
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "temperature": 0,
            "max_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": dict(schema)},
            },
        }
        if effort:
            body["reasoning_effort"] = effort
        return _parse(self._send(json.dumps(body).encode()), model)

    def models(self) -> list[str]:
        """The names of the models it offers. Raises ReadError if it cannot be reached or refuses the key."""
        try:
            return [str(model["id"]) for model in json.loads(self._send(None, "/models"))["data"]]
        except (ValueError, LookupError, TypeError) as error:
            raise ReadError(f"{self._url}/models: no list of models") from error

    def _send(self, body: bytes | None, path: str = "/chat/completions") -> bytes:
        deadline = time.monotonic() + self._timeout
        problem = "no time left"
        for attempt in range(1, self._attempts + 1):
            left = deadline - time.monotonic()
            if left <= 0:
                break
            request = urllib.request.Request(self._url + path, body, self._headers())  # noqa: S310 - checked in __init__
            wait = self._pause * 2 ** (attempt - 1)
            try:
                with self._opener.open(request, timeout=left) as reply:
                    data: bytes = reply.read(LONGEST_ANSWER)
                    return data
            except urllib.error.HTTPError as error:
                problem = f"HTTP {error.code}: {self._explain(error)}"
                if error.code not in TRY_AGAIN:
                    break
                wait = max(wait, _retry_after(error.headers.get("Retry-After")))
            except (OSError, http.client.HTTPException) as error:  # no network, no such host, too slow, cut off
                problem = str(getattr(error, "reason", error)) or type(error).__name__
            log.debug("AI service, attempt %d: %s", attempt, problem)
            if attempt < self._attempts:
                time.sleep(max(0.0, min(wait, deadline - time.monotonic())))
        raise ReadError(f"{self._url}: {problem}")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "User-Agent": f"receiptscan/{__version__}"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        return headers

    def _explain(self, error: urllib.error.HTTPError) -> str:
        """The service's own words, on one line, short, and without the key."""
        try:
            words = error.read(2000).decode("utf-8", "replace")
        except OSError:
            words = ""
        words = " ".join("".join(c if c.isprintable() else " " for c in words).split())
        return (words.replace(self._key, "<key>") if self._key else words)[:300] or str(error.reason)


def _retry_after(value: str | None) -> float:
    """Seconds to wait according to the service: a number or a date."""
    if not value:
        return 0.0
    if value.strip().isdigit():
        return float(value)
    try:
        return max(0.0, email.utils.parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError):
        return 0.0


def _parse(data: bytes, model: str) -> Answer:
    try:
        reply = json.loads(data)
        choice = reply["choices"][0]
        text = choice["message"]["content"] or ""
        used = reply.get("usage") or {}
        usage = {"in": int(used.get("prompt_tokens") or 0), "out": int(used.get("completion_tokens") or 0)}
        return Answer(str(text), choice.get("finish_reason") != "length", usage)
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        raise ReadError(f"{model}: the service sent something else than an answer ({type(error).__name__})") from error
