"""Pictures as files."""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from receiptscan.images import as_jpeg, as_png


@pytest.mark.parametrize("mode", ["RGB", "L"])
@pytest.mark.parametrize("quality", [80, 90, 94, 100])
def test_grain_fits_into_a_jpeg(mode: str, quality: int) -> None:
    """Every pixel different is more than the memory that Pillow sets aside for an optimized file."""
    grain = np.random.default_rng(1).integers(0, 256, (1200, 900, 3), np.uint8)
    picture = Image.fromarray(grain).convert(mode)
    data = as_jpeg(picture, quality, 300)
    with Image.open(io.BytesIO(data)) as again:
        again.load()
        assert (again.size, again.mode) == ((900, 1200), mode)
        assert again.info["dpi"] == (300, 300)
        assert np.abs(np.asarray(again, np.int16) - np.asarray(picture, np.int16)).mean() < 30


def test_usual_pages_are_optimized() -> None:
    page = np.full((1200, 900, 3), 255, np.uint8)
    page[100:140, 100:800] = 0
    picture = Image.fromarray(page)
    plain = io.BytesIO()
    picture.save(plain, "JPEG", quality=90, subsampling=0, dpi=(300, 300))
    assert len(as_jpeg(picture, 90, 300)) < len(plain.getvalue())


def test_other_errors_are_not_hidden() -> None:
    with pytest.raises(OSError, match="RGBA"):
        as_jpeg(Image.new("RGBA", (10, 10)), 90, 300)


def test_png_loses_nothing() -> None:
    grain = np.random.default_rng(1).integers(0, 256, (30, 20, 3), np.uint8)
    with Image.open(io.BytesIO(as_png(Image.fromarray(grain), 300))) as again:
        assert (np.asarray(again) == grain).all()
