"""Where settings come from, and that mistakes are found."""

from __future__ import annotations

from pathlib import Path

import pytest

from receiptscan import settings, stages


@pytest.fixture(autouse=True)
def no_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    empty = tmp_path / "empty.toml"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv(settings.FILE_VARIABLE, str(empty))


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_later_sources_win(tmp_path: Path) -> None:
    file = write(tmp_path / "c.toml", 'profile = "canon-p208ii"\n[trim]\nmargin_mm = 3\n[capture]\ndpi = 200\n')
    config = settings.load(file, ["trim.margin_mm=4"])
    assert config.stages["trim"].margin_mm == 4.0
    assert config.capture.dpi == 200
    assert config.capture.command[0] == "p208-sane-run", "from the profile"
    assert config.capture.attempts == 15, "the default"
    assert config.profile == "canon-p208ii"


def test_profile_on_the_command_line_wins(tmp_path: Path) -> None:
    file = write(tmp_path / "c.toml", 'profile = "canon-p208ii"\n')
    assert settings.load(file, profile="canon-p208ii-stock").profile == "canon-p208ii-stock"


@pytest.mark.parametrize("name", settings.profiles())
def test_profiles_are_valid(name: str) -> None:
    assert settings.load(profile=name).processing.stages


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("[trim]\nmargin = 3\n", "trim.margin"),
        ("[trimming]\nmargin_mm = 3\n", "trimming"),
        ("[trim]\nmargin_mm = -1\n", "trim.margin_mm"),
        ('[trim]\nmargin_mm = "3"\n', "trim.margin_mm"),
        ("[capture]\ndpi = 300.5\n", "capture.dpi"),
        ("[trim]\nmargin_mm = nan\n", "trim.margin_mm"),
        ("[capture]\ndpi = true\n", "capture.dpi"),
        ('[capture]\ncommand = "scanimage"\n', "capture.command"),
        ('[archive]\nformat = "bmp"\n', "archive.format"),
        ('[processing]\nstages = ["trim", "polish"]\n', "polish"),
        ('profile = "../secret"\n', "no profile"),
        ("[trim\n", "c.toml"),
        ("trim = 3\n", "trim"),
    ],
)
def test_mistakes_name_the_file_and_the_setting(tmp_path: Path, text: str, words: str) -> None:
    file = write(tmp_path / "c.toml", text)
    with pytest.raises(settings.ConfigError) as caught:
        settings.load(file)
    assert words in str(caught.value)
    assert "c.toml" in str(caught.value)


@pytest.mark.parametrize("text", ["trim.margin_mm", "margin_mm=3", "trim.margin_mm=wide", "=3"])
def test_mistakes_in_assignments(text: str) -> None:
    with pytest.raises(settings.ConfigError):
        settings.load(assignments=[text])


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(settings.ConfigError):
        settings.load(tmp_path / "missing.toml")


def test_what_is_shown_can_be_read_again(tmp_path: Path) -> None:
    first = settings.load(profile="canon-p208ii", assignments=['pdf.name=Køb "x" \\ {id}', "trim.margin_mm=2.5"])
    file = write(tmp_path / "again.toml", settings.describe(first))
    again = settings.load(file)
    assert again == first


def test_every_stage_has_a_documented_section() -> None:
    text = settings.reference()
    for name in stages.names():
        assert f"## [{name}]" in text


def test_the_documentation_is_up_to_date() -> None:
    file = Path(__file__).parent.parent / "docs" / "configuration.md"
    assert file.read_text(encoding="utf-8") == settings.reference(), (
        "run: PYTHONPATH=src python3 -m receiptscan config reference > docs/configuration.md"
    )
