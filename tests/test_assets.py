"""Tests for the bundled icon assets."""

from __future__ import annotations

import importlib.resources
import importlib.util
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _load_generator():
    spec = importlib.util.spec_from_file_location("make_icon", REPO / "scripts" / "make_icon.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_icon_assets_exist_and_have_valid_headers() -> None:
    assets = importlib.resources.files("uc").joinpath("assets")
    ppm = assets.joinpath("uc.ppm").read_bytes()
    ico = assets.joinpath("uc.ico").read_bytes()
    assert ppm.startswith(b"P6\n")  # binary PPM (Tk PhotoImage format)
    assert ico[:4] == b"\x00\x00\x01\x00"  # ICONDIR: reserved=0, type=1, count=1
    assert ico[6] == 128  # entry width (ICO entry starts at offset 6)
    assert len(ppm) > 128 * 128 * 3  # full frame of pixels


def test_icon_generator_matches_committed_assets() -> None:
    module = _load_generator()
    committed = REPO / "src" / "uc" / "assets"
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        rows = module.render_pixels()
        module.write_ppm(rows, tmp_path / "uc.ppm")
        module.write_ico(rows, tmp_path / "uc.ico")
        assert (tmp_path / "uc.ppm").read_bytes() == (committed / "uc.ppm").read_bytes()
        assert (tmp_path / "uc.ico").read_bytes() == (committed / "uc.ico").read_bytes()
