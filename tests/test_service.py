"""Talking to an AI service: what is sent, what happens when it fails, and where the key goes."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from fake_service import KEY, FakeService
from receiptscan.text.model import ReadError
from receiptscan.text.service import Service, encode_image, read_key

SCHEMA = {"type": "object"}


@pytest.fixture
def fake() -> Iterator[FakeService]:
    with FakeService().running() as service:
        service.details = {"total": 1}
        yield service


def ask(fake: FakeService, attempts: int = 3, timeout: float = 20) -> str:
    service = Service(fake.url, KEY, timeout, attempts, pause=0.01)
    return service.ask("details-model", "What is it?", ["data:image/jpeg;base64,AAAA"], SCHEMA, effort="low").text


def test_a_question(fake: FakeService) -> None:
    assert ask(fake) == '{"total": 1}'
    (sent,) = fake.requests
    assert fake.keys == [f"Bearer {KEY}"]
    assert sent["model"] == "details-model"
    assert sent["reasoning_effort"] == "low"
    assert sent["response_format"]["json_schema"]["schema"] == SCHEMA
    assert [part["type"] for part in sent["messages"][0]["content"]] == ["image_url", "text"]


def test_a_busy_service_is_asked_again(fake: FakeService) -> None:
    fake.codes = [503, 429]
    assert ask(fake) == '{"total": 1}'
    assert len(fake.requests) == 3


def test_it_gives_up_in_the_end(fake: FakeService) -> None:
    fake.codes = [500] * 9
    with pytest.raises(ReadError, match="HTTP 500"):
        ask(fake)
    assert len(fake.requests) == 3


def test_a_refusal_is_final_and_the_key_is_not_shown(fake: FakeService) -> None:
    fake.codes = [401]
    with pytest.raises(ReadError) as caught:
        ask(fake)
    assert len(fake.requests) == 1
    assert "no luck" in str(caught.value)
    assert "\n" not in str(caught.value)
    assert KEY not in str(caught.value)


def test_the_key_does_not_follow_a_redirection(fake: FakeService) -> None:
    with FakeService().running() as other:
        fake.codes, fake.location = [302], other.url + "/chat/completions"
        with pytest.raises(ReadError, match="HTTP 302"):
            ask(fake)
        assert other.requests == []


def test_nobody_there() -> None:
    with FakeService().running() as gone:
        pass
    with pytest.raises(ReadError, match="refused"):
        ask(gone, attempts=2)


@pytest.mark.parametrize(
    "url", ["", "inference.example/v1", "http://inference.example/v1", "file:///etc/passwd", "ftp://x/v1"]
)
def test_addresses_that_are_not_safe(url: str) -> None:
    with pytest.raises(ReadError, match="https"):
        Service(url, KEY, 10, 1)


def test_the_key_file(tmp_path: Path) -> None:
    file = tmp_path / "the key"
    file.write_text(f"{KEY}\n", encoding="ascii")
    assert read_key(file) == KEY
    assert read_key(Path()) == ""
    for content in ("", "two words here", "nøgle"):
        file.write_text(content, encoding="utf-8")
        with pytest.raises(ReadError) as caught:
            read_key(file)
        assert not content or content not in str(caught.value)
    with pytest.raises(ReadError, match="No such file"):
        read_key(tmp_path / "missing")


def test_images_are_sent_as_jpeg() -> None:
    assert encode_image(np.full((8, 8, 3), 200, np.uint8), 90).startswith("data:image/jpeg;base64,/9j/")
