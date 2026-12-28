"""Tests for the built-in Pillow image fallback converters."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from uc.imaging import (
    IMAGING_WARNING,
    ImagingError,
    has,
    imaging_convert,
    supported_extensions,
)


def test_supported_extensions() -> None:
    exts = supported_extensions()
    assert exts == sorted(exts)
    assert {"jpg", "jpeg", "png", "gif", "webp", "tif", "tiff", "bmp", "ico", "tga", "ppm"} <= set(
        exts
    )


def test_has_normalizes_extensions() -> None:
    assert has("png", "jpg")
    assert has(".PNG", "JPG")
    assert has("jpg", "webp")
    assert not has("pdf", "png")  # document format -> needs ImageMagick
    assert not has("svg", "png")  # vector -> needs ImageMagick
    assert not has("mp4", "png")  # video -> needs FFmpeg


def test_png_to_jpg_flattens_alpha(tmp_path: Path) -> None:
    source = tmp_path / "a.png"
    Image.new("RGBA", (4, 4), (255, 0, 0, 128)).save(source)
    jpg = tmp_path / "a.jpg"
    imaging_convert(source, jpg, "png", "jpg")
    # JPEG has no alpha channel; the converter must flatten onto white.
    assert Image.open(jpg).mode == "RGB"


def test_jpg_png_roundtrip(tmp_path: Path) -> None:
    source = tmp_path / "a.jpg"
    Image.new("RGB", (5, 3), (10, 200, 30)).save(source)
    png = tmp_path / "a.png"
    imaging_convert(source, png, "jpg", "png")
    back = tmp_path / "b.jpg"
    imaging_convert(png, back, "png", "jpg")
    assert Image.open(back).size == (5, 3)


def test_bmp_png_roundtrip(tmp_path: Path) -> None:
    source = tmp_path / "a.png"
    Image.new("RGBA", (3, 3), (1, 2, 3, 255)).save(source)
    bmp = tmp_path / "a.bmp"
    imaging_convert(source, bmp, "png", "bmp")
    back = tmp_path / "b.png"
    imaging_convert(bmp, back, "bmp", "png")
    assert Image.open(back).size == (3, 3)


def test_unknown_target_raises(tmp_path: Path) -> None:
    source = tmp_path / "a.png"
    Image.new("RGB", (2, 2)).save(source)
    with pytest.raises(ImagingError):
        imaging_convert(source, tmp_path / "a.xyz", "png", "xyz")


def test_failure_is_wrapped(tmp_path: Path) -> None:
    source = tmp_path / "a.png"
    source.write_bytes(b"not really an image")
    with pytest.raises(ImagingError):
        imaging_convert(source, tmp_path / "b.png", "png", "png")


def test_engine_falls_back_to_pillow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Real matrix + a real jpg; ImageMagick forced missing -> the engine must
    # route the pair to the built-in Pillow converter.
    from uc.engine import Engine
    from uc.matrix import load_default_matrix

    monkeypatch.setattr("uc.backends.shutil.which", lambda *_a, **_k: None)
    source = tmp_path / "p.jpg"
    Image.new("RGB", (8, 8), (10, 200, 30)).save(source)
    target = tmp_path / "p.png"
    result = Engine(load_default_matrix()).convert(source, target)
    assert result.ok
    assert result.pillow
    assert result.backend == "pillow"
    assert target.exists()
    assert any("not installed" in w for w in result.warnings)
    assert IMAGING_WARNING in result.warnings
