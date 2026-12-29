"""GUI integration tests using real Tk windows and simulated input.

These drive the actual widget code: simulated drag & drop events, simulated
Convert-button clicks, and faked message boxes for the dialog flows. They
require a display; on headless machines (including Linux CI runners) they
skip automatically. On GitHub's macOS runners — which are headless, and
where ``tk.Tk()`` blocks forever instead of raising — the whole module is
skipped; the same tests run on Windows CI and on any machine with a display.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest

tk = pytest.importorskip("tkinter")

from uc.gui import ConverterGUI  # noqa: E402
from uc.matrix import load_default_matrix, load_matrix  # noqa: E402

if sys.platform == "darwin" and os.environ.get("GITHUB_ACTIONS"):
    pytest.skip(
        "GUI integration tests need a display; GitHub's macOS runners are "
        "headless and tk.Tk() blocks there. Covered by Windows CI and local "
        "runs on machines with a display.",
        allow_module_level=True,
    )


class _FakeDropEvent:
    """Mimics the tkdnd drop event enough for _on_drop."""

    def __init__(self, data: str) -> None:
        self.data = data


class _FakeMessageBox:
    def __init__(self, answer: bool = True) -> None:
        self.answer = answer
        self.calls: list[tuple[str, str]] = []

    def askyesno(self, title: str, message: str = "", **kwargs: Any) -> bool:
        self.calls.append((title, message))
        return self.answer

    def showwarning(self, title: str, message: str = "", **kwargs: Any) -> None:
        self.calls.append((title, message))


def _make_root() -> tk.Tk:
    try:
        root = tk.Tk()
    except Exception as exc:  # TclError and friends on headless systems
        pytest.skip(f"no display available for GUI tests: {exc}")
    root.withdraw()
    return root


def _drop_data(paths: list[Path]) -> str:
    """Format paths as a Tcl list the way tkdnd does.

    Every path is brace-wrapped: Windows backslashes are escape characters
    in bare Tcl list elements, so unbraced paths get mangled by
    ``tk.splitlist`` (``\\U`` -> ``U``, ``\\t`` -> tab). Braces preserve
    them literally.
    """
    return " ".join(f"{{{p}}}" for p in paths)


def _settle(app: Any, root: tk.Tk, needle: str, timeout: float = 20.0) -> str:
    """Join the worker if any, then pump the event loop until the log shows needle."""
    if app.worker is not None:
        app.worker.join(timeout=timeout)
    deadline = time.time() + timeout
    text = ""
    while time.time() < deadline:
        root.update()
        text = app.log.get("1.0", "end-1c")
        if needle in text:
            break
        time.sleep(0.02)
    return text


@pytest.fixture()
def app_and_root(matrix_path: Path):
    root = _make_root()
    app = ConverterGUI(root, load_matrix(matrix_path))
    yield app, root
    root.destroy()


def _drop(app: Any, *paths: Path) -> None:
    app._on_drop(_FakeDropEvent(_drop_data(list(paths))))


def test_simulated_drop_adds_and_selects_files(app_and_root, tmp_path: Path) -> None:
    app, root = app_and_root
    first = tmp_path / "one.aaa"
    second = tmp_path / "two.aaa"
    first.write_bytes(b"1")
    second.write_bytes(b"2")
    _drop(app, first, second)
    root.update()
    assert app.files == [first, second]
    assert app.source_dir.get() == str(tmp_path)
    selection = set(app.listbox.curselection())  # type: ignore[no-untyped-call]
    assert selection == {0, 1}
    log_text = _settle(app, root, "drag & drop")
    assert "Added 2 file(s)" in log_text


def test_drop_folder_adds_its_files(app_and_root, tmp_path: Path) -> None:
    app, root = app_and_root
    folder = tmp_path / "batch"
    folder.mkdir()
    (folder / "a.aaa").write_bytes(b"a")
    (folder / "b.aaa").write_bytes(b"b")
    (folder / "nested").mkdir()  # top-level files only; nested ignored
    _drop(app, folder)
    root.update()
    assert set(app.files) == {folder / "a.aaa", folder / "b.aaa"}
    text = _settle(app, root, "drag & drop")
    assert "Added 2 file(s)" in text
    assert "1 folder(s) expanded" in text


def test_drop_duplicates_logs_warning(app_and_root, tmp_path: Path) -> None:
    app, root = app_and_root
    source = tmp_path / "one.aaa"
    source.write_bytes(b"1")
    _drop(app, source)
    root.update()
    _drop(app, source)  # second drop: already listed
    text = _settle(app, root, "Nothing added")
    assert "Nothing added" in text
    assert len(app.files) == 1


def test_convert_success_writes_output_and_logs(app_and_root, tmp_path: Path) -> None:
    app, root = app_and_root
    source = tmp_path / "in.aaa"
    source.write_bytes(b"payload")
    out_dir = tmp_path / "out"
    _drop(app, source)
    app.target_ext.set("bbb")
    app.target_dir.set(str(out_dir))
    app._convert_clicked()
    text = _settle(app, root, "Batch finished")
    target = out_dir / "in.bbb"
    assert target.read_bytes() == b"payload"
    assert "1 converted, 0 failed" in text
    assert "in.bbb" in text


def test_convert_failing_image_logs_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Real matrix + a fake .jpg. jpg->png is covered by the built-in Pillow
    # layer, so with ImageMagick missing the engine falls back to Pillow,
    # which cannot decode the bogus file (ImagingError); with ImageMagick
    # present the bogus jpg fails inside the tool (ConversionFailed). Either
    # way the GUI must log an error and produce no output. The messagebox is
    # faked defensively so no real modal dialog can ever block the test.
    fake_box = _FakeMessageBox(answer=False)
    monkeypatch.setattr("uc.gui.messagebox", fake_box)
    root = _make_root()
    app = ConverterGUI(root, load_default_matrix())
    try:
        source = tmp_path / "photo.jpg"
        source.write_bytes(b"not really a jpeg")
        out_dir = tmp_path / "out"
        _drop(app, source)
        app.target_ext.set("png")
        app.target_dir.set(str(out_dir))
        app._convert_clicked()
        text = _settle(app, root, "Batch finished")
        # Whichever path failed (built-in Pillow or the external tool), the
        # batch must report a failure, produce no output, and log the error.
        assert "1 failed" in text
        assert not (out_dir / "photo.png").exists()
        assert "image conversion failed" in text or "Conversion failed" in text
    finally:
        root.destroy()


def test_unknown_target_best_effort_when_user_accepts(
    app_and_root, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, root = app_and_root
    fake_box = _FakeMessageBox(answer=True)
    monkeypatch.setattr("uc.gui.messagebox", fake_box)
    source = tmp_path / "in.aaa"
    source.write_bytes(b"payload")
    out_dir = tmp_path / "out"
    _drop(app, source)
    app.target_ext.set("zzz")  # not in the matrix; family 'testfam' covers aaa
    app.target_dir.set(str(out_dir))
    app._convert_clicked()
    text = _settle(app, root, "Batch finished")
    assert fake_box.calls, "user must be asked about the unknown conversion"
    assert (out_dir / "in.zzz").read_bytes() == b"payload"
    assert "Best-effort" in text
    assert "1 converted, 0 failed" in text


def test_unknown_target_skipped_when_user_declines(
    app_and_root, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, root = app_and_root
    fake_box = _FakeMessageBox(answer=False)
    monkeypatch.setattr("uc.gui.messagebox", fake_box)
    source = tmp_path / "in.aaa"
    source.write_bytes(b"payload")
    out_dir = tmp_path / "out"
    _drop(app, source)
    app.target_ext.set("zzz")
    app.target_dir.set(str(out_dir))
    app._convert_clicked()
    # Declining the only (unknown) conversion leaves an empty plan: the GUI
    # logs the decline and "Nothing to convert." without starting a batch.
    text = _settle(app, root, "Nothing to convert")
    assert fake_box.calls
    assert not (out_dir / "in.zzz").exists()
    assert "declined" in text


def test_unknown_target_without_family_cannot_attempt(app_and_root, tmp_path: Path) -> None:
    app, root = app_and_root
    source = tmp_path / "data.ccc"  # no matrix pair ccc->zzz, no family for ccc
    source.write_bytes(b"x")
    out_dir = tmp_path / "out"
    _drop(app, source)
    app.target_ext.set("zzz")
    app.target_dir.set(str(out_dir))
    app._convert_clicked()
    text = _settle(app, root, "Nothing to convert")
    assert "cannot attempt" in text
    assert not (out_dir / "data.zzz").exists()


def test_convert_with_empty_list_warns(app_and_root) -> None:
    app, root = app_and_root
    fake_box = _FakeMessageBox()
    import uc.gui

    original = uc.gui.messagebox
    uc.gui.messagebox = fake_box  # type: ignore[assignment]
    try:
        app._convert_clicked()
        root.update()
        assert fake_box.calls
        assert app.worker is None
    finally:
        uc.gui.messagebox = original  # type: ignore[assignment]


def test_convert_without_selection_falls_back_to_all_listed(app_and_root, tmp_path: Path) -> None:
    app, root = app_and_root
    first = tmp_path / "one.aaa"
    second = tmp_path / "two.aaa"
    first.write_bytes(b"1")
    second.write_bytes(b"2")
    _drop(app, first, second)
    # Simulate the user clearing (or never making) a selection.
    app.listbox.selection_clear(0, "end")  # type: ignore[no-untyped-call]
    root.update()
    out_dir = tmp_path / "out"
    app.target_ext.set("bbb")
    app.target_dir.set(str(out_dir))
    app._convert_clicked()
    text = _settle(app, root, "Batch finished")
    assert "No selection" in text
    assert (out_dir / "one.bbb").read_bytes() == b"1"
    assert (out_dir / "two.bbb").read_bytes() == b"2"
    assert "2 converted, 0 failed" in text


def test_candidates_and_hint_follow_selection(app_and_root, tmp_path: Path) -> None:
    app, root = app_and_root
    first = tmp_path / "one.aaa"  # aaa -> bbb
    second = tmp_path / "two.mmm"  # mmm -> nnn (lossy)
    first.write_bytes(b"1")
    second.write_bytes(b"2")
    _drop(app, first, second)
    root.update()
    values = set(app.combo.cget("values"))  # type: ignore[no-untyped-call]
    assert {"bbb", "nnn"} <= values
    # Unknown target: hint must warn and mention the family fallback.
    app.target_ext.set("zzz")
    app._update_hint()
    hint = app.format_hint.cget("text")  # type: ignore[no-untyped-call]
    assert "no predefined conversion" in hint
    assert "testfam" in hint
    # Known target: hint clears (deselect the file whose target isn't bbb).
    app.listbox.selection_clear(1)  # type: ignore[no-untyped-call]
    app.target_ext.set("bbb")
    app._update_hint()
    assert app.format_hint.cget("text") == ""  # type: ignore[no-untyped-call]


def test_missing_backend_prompts_install(app_and_root, tmp_path: Path) -> None:
    app, root = app_and_root
    fake_box = _FakeMessageBox(answer=False)
    import uc.gui

    original = uc.gui.messagebox
    uc.gui.messagebox = fake_box  # type: ignore[assignment]
    try:
        source = tmp_path / "q.qqq"
        source.write_bytes(b"x")
        out_dir = tmp_path / "out"
        _drop(app, source)
        app.target_ext.set("rrr")
        app.target_dir.set(str(out_dir))
        app._convert_clicked()
        root.update()
        # The user was asked about installing the missing tool...
        assert fake_box.calls
        assert "Install" in fake_box.calls[0][0]
        # ...and declining still runs the batch, which fails per-file.
        text = _settle(app, root, "Batch finished")
        assert "1 failed" in text
        assert not (out_dir / "q.rrr").exists()
    finally:
        uc.gui.messagebox = original  # type: ignore[assignment]


def test_missing_backend_install_then_continue(app_and_root, tmp_path: Path) -> None:
    app, root = app_and_root
    fake_box = _FakeMessageBox(answer=True)
    import uc.gui

    original = uc.gui.messagebox
    uc.gui.messagebox = fake_box  # type: ignore[assignment]
    try:
        source = tmp_path / "q.qqq"
        source.write_bytes(b"x")
        out_dir = tmp_path / "out"
        _drop(app, source)
        app.target_ext.set("rrr")
        app.target_dir.set(str(out_dir))
        app._convert_clicked()
        # Accepting runs the installer in a thread ("python -c pass", a
        # harmless no-op) and then continues the batch automatically. The
        # test backend's verify block still rejects python, so the file
        # fails — what matters is install -> batch-continue completing.
        text = _settle(app, root, "Batch finished", timeout=60)
        assert fake_box.calls
        assert "1 failed" in text
    finally:
        uc.gui.messagebox = original  # type: ignore[assignment]


def test_native_covered_pair_does_not_prompt_install(app_and_root, tmp_path: Path) -> None:
    # md->html has a built-in converter, so a missing pandoc must NOT prompt.
    from uc.engine import Engine
    from uc.matrix import load_default_matrix

    app, root = app_and_root
    app.matrix = load_default_matrix()
    app.engine = Engine(app.matrix)
    fake_box = _FakeMessageBox(answer=False)
    import uc.gui

    original = uc.gui.messagebox
    uc.gui.messagebox = fake_box  # type: ignore[assignment]
    try:
        source = tmp_path / "doc.md"
        source.write_text("# Hi\n", encoding="utf-8")
        out_dir = tmp_path / "out"
        _drop(app, source)
        app.target_ext.set("html")
        app.target_dir.set(str(out_dir))
        app._convert_clicked()
        root.update()
        prompts = [call for call in fake_box.calls if "Install" in call[0]]
        assert not prompts, "native-covered pair must not trigger an install prompt"
        # Whether pandoc is installed or the built-in converter runs, the
        # file converts either way.
        text = _settle(app, root, "Batch finished")
        assert "1 converted" in text
    finally:
        uc.gui.messagebox = original  # type: ignore[assignment]


def test_pillow_covered_pair_does_not_prompt_install(
    app_and_root, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # jpg->png is covered by the built-in Pillow layer, so even with
    # ImageMagick forced missing the GUI must NOT offer to install it, and the
    # conversion must run through Pillow.
    from PIL import Image

    from uc.engine import Engine
    from uc.matrix import load_default_matrix

    app, root = app_and_root
    app.matrix = load_default_matrix()
    app.engine = Engine(app.matrix)
    monkeypatch.setattr("uc.backends.shutil.which", lambda *_a, **_k: None)
    fake_box = _FakeMessageBox(answer=False)
    import uc.gui

    original = uc.gui.messagebox
    uc.gui.messagebox = fake_box  # type: ignore[assignment]
    try:
        source = tmp_path / "photo.jpg"
        Image.new("RGB", (8, 8), (10, 200, 30)).save(source)
        out_dir = tmp_path / "out"
        _drop(app, source)
        app.target_ext.set("png")
        app.target_dir.set(str(out_dir))
        app._convert_clicked()
        root.update()
        prompts = [call for call in fake_box.calls if "Install" in call[0]]
        assert not prompts, "Pillow-covered pair must not prompt to install ImageMagick"
        text = _settle(app, root, "Batch finished")
        assert "1 converted" in text
        assert "pillow" in text
    finally:
        uc.gui.messagebox = original  # type: ignore[assignment]
