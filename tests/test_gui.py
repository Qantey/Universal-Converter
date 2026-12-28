"""Smoke test for the GUI module.

Rendering is not tested (CI runners are headless); the module must at
least import cleanly when tkinter is available.
"""

from __future__ import annotations

import pytest

pytest.importorskip("tkinter", reason="tkinter unavailable")


def test_gui_module_imports() -> None:
    import uc.gui

    assert hasattr(uc.gui, "run_gui")
    assert hasattr(uc.gui, "ConverterGUI")
