"""Tkinter GUI for Universal Converter.

Theme: dark grey background with orange accents. The GUI is a thin view
over the same engine the CLI uses; all conversion logic, warnings and
best-effort behavior live in :mod:`uc.engine` and the matrix data.

The app is headless-first: everything here is optional and the CLI
(``uc``) remains the primary interface. No network access happens at
runtime unless the user explicitly installs a missing backend.
"""

from __future__ import annotations

import functools
import importlib.resources
import queue
import shlex
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from tkinter import (
    BOTH,
    DISABLED,
    END,
    EXTENDED,
    LEFT,
    RIGHT,
    Button,
    Entry,
    Frame,
    Label,
    LabelFrame,
    Listbox,
    PhotoImage,
    Radiobutton,
    StringVar,
    Text,
    Tk,
    Widget,
    X,
    filedialog,
    messagebox,
    ttk,
)
from typing import Any

from uc import __version__, imaging, native
from uc.backends import Backend
from uc.engine import LOSSLESS, SPEED, Engine
from uc.errors import UCError
from uc.matrix import Matrix, load_default_matrix

# --- Theme: dark grey + orange -------------------------------------------------

BG = "#2b2b2b"
PANEL = "#3c3f41"
FIELD = "#313335"
FG = "#e8e8e8"
FG_DIM = "#9e9e9e"
ORANGE = "#ff8c1a"
RED = "#ff6b6b"
ON_ORANGE = "#1e1e1e"

LOG_COLORS = {"info": FG, "warn": ORANGE, "error": RED, "dim": FG_DIM}


class ConverterGUI:
    """Main application window."""

    def __init__(self, root: Tk, matrix: Matrix, drag_and_drop: bool = False) -> None:
        self.root = root
        self.matrix = matrix
        self.drag_and_drop = drag_and_drop
        self.engine = Engine(matrix)
        self.files: list[Path] = []
        self.log_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.stop_event = threading.Event()
        self.worker: threading.Thread | None = None
        self._installing: set[str] = set()
        self._scan_result: dict[str, str | None] = {}
        self._pending_batch: tuple[list[tuple[Path, Path, bool]], str, str] | None = None
        self._icon_photo: PhotoImage | None = None

        self.source_dir = StringVar(value="")
        self.target_dir = StringVar(value="")
        self.target_ext = StringVar(value="")
        self.mode_var = StringVar(value=SPEED)

        self._style()
        self._build()
        self._apply_window_icon()
        self.root.after(100, self._poll_queue)
        self._scan_tools_async()

    # --- construction -----------------------------------------------------------

    def _style(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "TCombobox",
            fieldbackground=FIELD,
            background=PANEL,
            foreground=FG,
            arrowcolor=ORANGE,
            selectbackground=ORANGE,
            selectforeground=ON_ORANGE,
            bordercolor=PANEL,
            lightcolor=PANEL,
            darkcolor=PANEL,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", FIELD)],
            foreground=[("readonly", FG)],
        )

    def _button(
        self, parent: Widget, text: str, command: Callable[[], None], *, accent: bool = False
    ) -> Button:
        return Button(
            parent,
            text=text,
            command=command,
            bg=ORANGE if accent else PANEL,
            fg=ON_ORANGE if accent else FG,
            activebackground=ORANGE,
            activeforeground=ON_ORANGE if accent else FG,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
        )

    def _build(self) -> None:
        root = self.root
        root.configure(bg=BG)

        header = Frame(root, bg=BG)
        header.pack(fill=X, padx=12, pady=(10, 4))
        Label(
            header,
            text="Universal Converter",
            bg=BG,
            fg=ORANGE,
            font=("Segoe UI", 15, "bold"),
        ).pack(side=LEFT)
        Label(header, text=f"v{__version__}", bg=BG, fg=FG_DIM).pack(side=LEFT, padx=8)

        # Source ----------------------------------------------------------------
        source_frame = LabelFrame(root, text=" Source ", bg=BG, fg=ORANGE, padx=8, pady=6)
        source_frame.pack(fill=X, padx=12, pady=4)
        row = Frame(source_frame, bg=BG)
        row.pack(fill=X)
        Entry(
            row,
            textvariable=self.source_dir,
            bg=FIELD,
            fg=FG,
            insertbackground=ORANGE,
            relief="flat",
        ).pack(side=LEFT, fill=X, expand=True, padx=(0, 6))
        self._button(row, "Browse…", self._browse_source).pack(side=LEFT, padx=2)
        self._button(row, "Add files…", self._add_files).pack(side=LEFT, padx=2)
        self._button(row, "Clear", self._clear_files).pack(side=LEFT, padx=2)
        self.listbox = Listbox(
            source_frame,
            bg=FIELD,
            fg=FG,
            selectbackground=ORANGE,
            selectforeground=ON_ORANGE,
            relief="flat",
            highlightthickness=0,
            height=8,
            selectmode=EXTENDED,
            activestyle="none",
        )
        self.listbox.pack(fill=X, pady=(6, 0))
        self.listbox.bind("<<ListboxSelect>>", lambda _event: self._update_candidates())
        if self.drag_and_drop:
            self._register_dnd()
        Label(
            source_frame,
            text="Drag & drop files here, or use Browse… / Add files…",
            bg=BG,
            fg=FG_DIM,
        ).pack(anchor="w", pady=(4, 0))

        # Target ----------------------------------------------------------------
        target_frame = LabelFrame(root, text=" Target location ", bg=BG, fg=ORANGE, padx=8, pady=6)
        target_frame.pack(fill=X, padx=12, pady=4)
        row = Frame(target_frame, bg=BG)
        row.pack(fill=X)
        Entry(
            row,
            textvariable=self.target_dir,
            bg=FIELD,
            fg=FG,
            insertbackground=ORANGE,
            relief="flat",
        ).pack(side=LEFT, fill=X, expand=True, padx=(0, 6))
        self._button(row, "Browse…", self._browse_target).pack(side=LEFT, padx=2)
        Label(
            target_frame,
            text="Leave empty to write results next to the source files.",
            bg=BG,
            fg=FG_DIM,
        ).pack(anchor="w", pady=(4, 0))

        # Format + focus ----------------------------------------------------------
        fmt_frame = LabelFrame(
            root, text=" Target format & focus ", bg=BG, fg=ORANGE, padx=8, pady=6
        )
        fmt_frame.pack(fill=X, padx=12, pady=4)
        row = Frame(fmt_frame, bg=BG)
        row.pack(fill=X)
        Label(row, text="to", bg=BG, fg=FG).pack(side=LEFT, padx=(0, 6))
        self.combo = ttk.Combobox(
            row, textvariable=self.target_ext, values=[], width=14, state="normal"
        )
        self.combo.pack(side=LEFT, padx=(0, 16))
        Label(row, text="Focus:", bg=BG, fg=FG).pack(side=LEFT, padx=(0, 6))
        for label, value in (("Speed", SPEED), ("Lossless", LOSSLESS)):
            Radiobutton(
                row,
                text=label,
                variable=self.mode_var,
                value=value,
                bg=BG,
                fg=FG,
                selectcolor=PANEL,
                activebackground=BG,
                activeforeground=ORANGE,
                highlightthickness=0,
                command=self._on_mode_change,
            ).pack(side=LEFT, padx=4)
        self.format_hint = Label(
            fmt_frame, text="", bg=BG, fg=FG_DIM, wraplength=760, justify="left"
        )
        self.format_hint.pack(anchor="w", pady=(4, 0))

        # Tools -------------------------------------------------------------------
        tools_frame = LabelFrame(
            root, text=" Backend tools (auto-scanned) ", bg=BG, fg=ORANGE, padx=8, pady=6
        )
        tools_frame.pack(fill=BOTH, padx=12, pady=4)
        tools_row = Frame(tools_frame, bg=BG)
        tools_row.pack(fill=X)
        self.tools_rows = Frame(tools_frame, bg=BG)
        self.tools_rows.pack(fill=X, pady=(4, 0))
        self._button(tools_row, "Rescan", self._scan_tools_async).pack(side=RIGHT)

        # Actions -------------------------------------------------------------------
        actions = Frame(root, bg=BG)
        actions.pack(fill=X, padx=12, pady=6)
        self.convert_button = self._button(actions, "Convert", self._convert_clicked, accent=True)
        self.convert_button.configure(font=("Segoe UI", 11, "bold"))
        self.convert_button.pack(side=LEFT)
        self.stop_button = self._button(actions, "Stop", self._stop_clicked)
        self.stop_button.pack(side=LEFT, padx=8)
        self.stop_button.configure(state=DISABLED)

        # Log -------------------------------------------------------------------------
        log_frame = LabelFrame(root, text=" Log ", bg=BG, fg=ORANGE, padx=8, pady=6)
        log_frame.pack(fill=BOTH, expand=True, padx=12, pady=(4, 12))
        self.log = Text(
            log_frame,
            bg="#262626",
            fg=FG,
            insertbackground=ORANGE,
            relief="flat",
            height=10,
            state=DISABLED,
            wrap="word",
        )
        self.log.pack(fill=BOTH, expand=True)
        for tag, color in LOG_COLORS.items():
            self.log.tag_configure(tag, foreground=color)

    # --- logging -------------------------------------------------------------------

    def _log(self, kind: str, message: str) -> None:
        self.log_queue.put((kind, message))

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.log_queue.get_nowait()
                if kind == "__tools_done__":
                    assert isinstance(payload, dict)
                    self._rebuild_tools(payload)
                elif kind == "__tools_rescan__":
                    self._scan_tools_async()
                elif kind == "__batch_done__":
                    self.convert_button.configure(state="normal")
                    self.stop_button.configure(state=DISABLED)
                elif kind == "__start_pending_batch__":
                    pending = self._pending_batch
                    self._pending_batch = None
                    if pending is not None:
                        plan, mode, target_ext = pending
                        self._start_batch(plan, mode, target_ext)
                else:
                    self.log.configure(state="normal")
                    self.log.insert(END, str(payload) + "\n", kind)
                    self.log.see(END)
                    self.log.configure(state=DISABLED)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    # --- file selection ---------------------------------------------------------------

    def _browse_source(self) -> None:
        directory = filedialog.askdirectory(title="Choose source folder")
        if not directory:
            return
        self.source_dir.set(directory)
        base = Path(directory)
        self.files = sorted(p for p in base.iterdir() if p.is_file())
        self._refresh_file_list()
        self._log("dim", f"{len(self.files)} file(s) listed from {directory}")

    def _browse_target(self) -> None:
        directory = filedialog.askdirectory(title="Choose target folder")
        if directory:
            self.target_dir.set(directory)

    def _add_files(self) -> None:
        paths = filedialog.askopenfilenames(title="Add files to convert")
        if not paths:
            return
        existing = set(self.files)
        for raw in paths:
            path = Path(raw)
            if path not in existing:
                self.files.append(path)
                existing.add(path)
        self._refresh_file_list()

    def _clear_files(self) -> None:
        self.files = []
        self._refresh_file_list()

    def _refresh_file_list(self) -> None:
        self.listbox.delete(0, END)
        for path in self.files:
            ext = path.suffix.lstrip(".").lower() or "(no extension)"
            self.listbox.insert(END, f"{path.name}   [{ext}]")
        self._update_candidates()

    def _selected_paths(self) -> list[Path]:
        indices = self.listbox.curselection()  # type: ignore[no-untyped-call]
        return [self.files[i] for i in indices if i < len(self.files)]

    # --- format candidates ----------------------------------------------------------------

    def _update_candidates(self) -> None:
        selected = self._selected_paths() or self.files
        extensions = {p.suffix.lstrip(".").lower() for p in selected if p.suffix}
        candidates: set[str] = set()
        for ext in extensions:
            candidates.update(self.matrix.targets_for(ext))
        values = sorted(candidates)
        self.combo.configure(values=values)
        current = self.target_ext.get().strip().lstrip(".").lower()
        if values:
            if current in values:
                pass
            elif current:
                self.combo.set(current)
            else:
                self.combo.set(values[0])
        else:
            self.combo.set(current)
        self._update_hint()

    def _update_hint(self) -> None:
        target_ext = self.target_ext.get().strip().lstrip(".").lower()
        selected = self._selected_paths()
        if not target_ext or not selected:
            self.format_hint.configure(text="")
            return
        unknown = [
            p
            for p in selected
            if self.matrix.find(p.suffix.lstrip(".").lower(), target_ext) is None
        ]
        if unknown:
            families = {
                self.matrix.family_for_extension(p.suffix.lstrip(".").lower()) for p in unknown
            }
            family_names = sorted({f.name for f in families if f})
            note = f" ({', '.join(family_names)} best-effort available)" if family_names else ""
            self.format_hint.configure(
                text=f"{len(unknown)} of {len(selected)} selected file(s) have no predefined "
                f"conversion to .{target_ext}{note}. You will be asked before attempting them."
            )
        else:
            self.format_hint.configure(text="")

    def _on_mode_change(self) -> None:
        if self.mode_var.get() == LOSSLESS:
            self._log("dim", "Lossless focus: lossy targets will produce warnings.")
        else:
            self._log("dim", "Speed focus: stream-copy remux will be tried first where possible.")

    # --- backend tools ------------------------------------------------------------------

    def _scan_tools_async(self) -> None:
        def scan() -> None:
            statuses: dict[str, str | None] = {}
            for name, backend in self.matrix.backends.items():
                statuses[name] = backend.find_binary()
            self.log_queue.put(("__tools_done__", statuses))

        threading.Thread(target=scan, daemon=True).start()

    def _rebuild_tools(self, statuses: dict[str, str | None]) -> None:
        for widget in self.tools_rows.winfo_children():
            widget.destroy()
        for name, backend in sorted(self.matrix.backends.items()):
            row = Frame(self.tools_rows, bg=BG)
            row.pack(fill=X, pady=1)
            Label(row, text=backend.label, bg=BG, fg=FG, width=14, anchor="w").pack(side=LEFT)
            binary = statuses.get(name)
            if binary:
                Label(row, text="available", bg=BG, fg=ORANGE).pack(side=LEFT, padx=(0, 8))
                Label(row, text=binary, bg=BG, fg=FG_DIM).pack(side=LEFT)
            else:
                Label(row, text="missing", bg=BG, fg=FG_DIM).pack(side=LEFT, padx=(0, 8))
                if name not in self._installing:
                    self._button(
                        row,
                        "Install…",
                        functools.partial(self._install_backend, backend),
                    ).pack(side=LEFT)

    def _install_backend(self, backend: Backend) -> None:
        command = backend.install_command()
        if command is None:
            messagebox.showwarning(
                "No installer",
                f"No installer is defined for {backend.label} on this platform."
                f"\n\n{backend.install}",
            )
            return
        if not messagebox.askyesno(
            f"Install {backend.label}?",
            f"Run:\n\n  {command}\n\nThis requires an internet connection. Continue?",
        ):
            return
        self._installing.add(backend.name)
        threading.Thread(target=self._install_worker, args=(backend,), daemon=True).start()

    def _install_worker(self, backend: Backend) -> None:
        """Run a backend installer (no dialog); logs, rescans, and updates
        the cached availability when done."""
        command = backend.install_command() or ""
        if not command:
            self._log("error", f"No installer command for {backend.label} on this platform.")
            self._installing.discard(backend.name)
            self.log_queue.put(("__tools_rescan__", ""))
            return
        self._log("dim", f"Installing {backend.label}: {command}")
        try:
            completed = subprocess.run(
                shlex.split(command), capture_output=True, text=True, timeout=1800
            )
        except (OSError, subprocess.SubprocessError) as exc:
            self._log("error", f"Install failed: {exc}")
        else:
            tail = (completed.stderr or completed.stdout or "").strip()
            if completed.returncode == 0:
                self._log("info", f"{backend.label} installed successfully.")
            else:
                self._log(
                    "error",
                    f"Installer exited with code {completed.returncode}. "
                    f"On Linux you may need sudo: {command}",
                )
                if tail:
                    self._log("dim", tail[-1500:])
        finally:
            self._installing.discard(backend.name)
            self._scan_result[backend.name] = backend.find_binary()
            self.log_queue.put(("__tools_rescan__", ""))

    # --- conversion ---------------------------------------------------------------------------

    def _convert_clicked(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        selected = self._selected_paths()
        if not selected and self.files:
            selected = list(self.files)
            self._log("dim", f"No selection; converting all {len(selected)} listed file(s).")
        if not selected:
            messagebox.showwarning("No files", "Add or drop files into the source list first.")
            return
        target_ext = self.target_ext.get().strip().lstrip(".").lower()
        if not target_ext:
            messagebox.showwarning("No format", "Enter or pick a target format extension.")
            return

        target_dir_text = self.target_dir.get().strip()
        if target_dir_text:
            target_dir = Path(target_dir_text)
        else:
            target_dir = selected[0].parent
            self._log("dim", f"Target folder not set; writing next to sources ({target_dir}).")

        plan: list[tuple[Path, Path, bool]] = []  # (source, target, best_effort)
        skipped_same = 0
        unknown: list[tuple[Path, Path, bool]] = []
        for source in selected:
            source_ext = source.suffix.lstrip(".").lower()
            if source_ext == target_ext:
                skipped_same += 1
                continue
            target = target_dir / f"{source.stem}.{target_ext}"
            if self.matrix.find(source_ext, target_ext) is not None:
                plan.append((source, target, False))
            else:
                family = self.matrix.family_for_extension(source_ext)
                unknown.append((source, target, family is not None))

        if skipped_same:
            self._log("dim", f"Skipped {skipped_same} file(s): already .{target_ext}.")

        attemptable = [item for item in unknown if item[2]]
        for source, _target, _ok in (item for item in unknown if not item[2]):
            self._log(
                "error",
                f"{source.name}: no predefined conversion to .{target_ext} and no compatible "
                "tool family — cannot attempt this one.",
            )
        if attemptable:
            lines = "\n".join(
                f"  • {source.name} → .{target_ext}" for source, _t, _ok in attemptable
            )
            proceed = messagebox.askyesno(
                "Unrecognized conversions",
                "These conversions are not in the matrix:\n\n"
                f"{lines}\n\n"
                "Attempt them as best-effort conversions?\n"
                "Choosing No skips only these files; everything else still converts.",
            )
            if proceed:
                plan.extend((source, target, True) for source, target, _ok in attemptable)
            else:
                for source, _t, _ok in attemptable:
                    self._log("dim", f"Skipped {source.name} (user declined best-effort).")

        if not plan:
            self._log("warn", "Nothing to convert.")
            return

        mode = self.mode_var.get()
        missing = self._missing_backends_for_plan(plan)
        if missing:
            lines = "\n".join(
                f"  • {backend.label}: " + ", ".join(pairs[:4]) + ("…" if len(pairs) > 4 else "")
                for backend, pairs in missing
            )
            install = messagebox.askyesno(
                "Install missing tools?",
                "These conversions need tools that are not installed:\n\n"
                f"{lines}\n\n"
                "Install them now? (requires an internet connection)\n"
                "Choosing No converts everything else; built-in basic "
                "conversions are used where available.",
            )
            if install:
                self._pending_batch = (plan, mode, target_ext)
                self._log("dim", "Installing missing tools, then continuing the batch…")
                self._install_missing_then_batch(missing)
                return
        self._start_batch(plan, mode, target_ext)

    def _start_batch(self, plan: list[tuple[Path, Path, bool]], mode: str, target_ext: str) -> None:
        if mode == LOSSLESS:
            selected_exts = {p.suffix.lstrip(".").lower() for p, _t, _b in plan}
            lossy_targets = sorted(
                {
                    c.target_ext
                    for (s_ext, _t), c in self.matrix.conversions.items()
                    if c.lossy and s_ext in selected_exts
                }
            )
            if lossy_targets:
                self._log(
                    "warn",
                    "Lossless focus with lossy targets in this batch: "
                    + ", ".join(f".{e}" for e in lossy_targets),
                )
        self.stop_event.clear()
        self.convert_button.configure(state=DISABLED)
        self.stop_button.configure(state="normal")
        self._log("info", f"Starting batch: {len(plan)} file(s), mode={mode}, target=.{target_ext}")
        self.worker = threading.Thread(target=self._run_batch, args=(plan, mode), daemon=True)
        self.worker.start()

    def _missing_backends_for_plan(
        self, plan: list[tuple[Path, Path, bool]]
    ) -> list[tuple[Backend, list[str]]]:
        """Backends the plan needs that are neither installed nor covered by
        a built-in conversion, and that have an installer on this platform."""
        missing: dict[str, tuple[Backend, list[str]]] = {}
        for source, target, best_effort in plan:
            source_ext = source.suffix.lstrip(".").lower()
            target_ext = target.suffix.lstrip(".").lower()
            if imaging.has(source_ext, target_ext) or native.has(source_ext, target_ext):
                continue  # built-in fallback covers it; nothing to install
            conversion = self.matrix.find(source_ext, target_ext)
            backend_name: str | None = conversion.backend_name if conversion else None
            if backend_name is None and best_effort:
                family = self.matrix.family_for_extension(source_ext)
                backend_name = family.backend_name if family else None
            if backend_name is None:
                continue
            backend = self.matrix.backends[backend_name]
            if backend.install_command() is None:
                continue  # no installer here; per-file errors will guide
            if backend_name in self._scan_result:
                available = self._scan_result[backend_name] is not None
            else:
                available = backend.find_binary() is not None
            if not available:
                _first, pairs = missing.setdefault(backend_name, (backend, []))
                pairs.append(f"{source.name} → .{target_ext}")
        return [(backend, pairs) for backend, pairs in missing.values()]

    def _install_missing_then_batch(self, missing: list[tuple[Backend, list[str]]]) -> None:
        def run_all() -> None:
            for backend, _pairs in missing:
                self._install_worker(backend)
            self.log_queue.put(("__start_pending_batch__", ""))

        threading.Thread(target=run_all, daemon=True).start()

    def _run_batch(self, plan: list[tuple[Path, Path, bool]], mode: str) -> None:
        converted = 0
        failed = 0
        for source, target, best_effort in plan:
            if self.stop_event.is_set():
                self._log("warn", "Stopped by user.")
                break
            if target.exists():
                self._log("dim", f"Overwriting existing {target.name}")
            try:
                if best_effort:
                    result = self.engine.best_effort(source, target, mode=mode)
                else:
                    result = self.engine.convert(source, target, mode=mode)
            except UCError as exc:
                failed += 1
                self._log("error", f"{source.name}: {exc}")
                continue
            converted += 1
            if result.best_effort:
                suffix = ", best-effort"
            elif result.pillow or result.native:
                suffix = ", built-in"
            else:
                suffix = ""
            self._log(
                "info",
                f"{source.name} -> {target.name}  [{result.backend}, "
                f"{result.duration_ms} ms{suffix}]",
            )
            for warning in result.warnings:
                self._log("warn", f"{source.name}: {warning}")
        self._log("info", f"Batch finished: {converted} converted, {failed} failed.")
        self.log_queue.put(("__batch_done__", ""))

    def _stop_clicked(self) -> None:
        self.stop_event.set()
        self._log("dim", "Stop requested; finishing current file…")

    # --- drag & drop ----------------------------------------------------------------

    def _register_dnd(self) -> None:
        from tkinterdnd2 import DND_FILES

        # Register on the whole window AND the listbox so drops land
        # regardless of where the user releases. tkinterdnd2 injects these
        # methods onto widgets at runtime.
        widgets: list[Any] = [self.root, self.listbox]
        for widget in widgets:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self._on_drop)

    def _on_drop(self, event: Any) -> None:
        raw = getattr(event, "data", "")
        if not raw:
            return
        existing = set(self.files)
        added: list[Path] = []
        folder_count = 0
        for item in self.listbox.tk.splitlist(str(raw)):
            path = Path(item)
            try:
                if path.is_dir():
                    folder_count += 1
                    children = sorted(path.iterdir())
                elif path.is_file():
                    children = [path]
                else:
                    children = []
            except OSError:
                children = []
            for child in children:
                if child.is_file() and child not in existing:
                    self.files.append(child)
                    existing.add(child)
                    added.append(child)
        if not added:
            self._log(
                "warn",
                "Nothing added from the drop (only files and folders are "
                "accepted; duplicates are skipped).",
            )
            return
        if not self.source_dir.get():
            self.source_dir.set(str(added[0].parent))
        self._refresh_file_list()
        added_set = set(added)
        for index, path in enumerate(self.files):
            if path in added_set:
                self.listbox.selection_set(index)
        folders_note = f" ({folder_count} folder(s) expanded)" if folder_count else ""
        self._log("info", f"Added {len(added)} file(s) via drag & drop{folders_note}.")

    # --- window icon -------------------------------------------------------------------

    def _apply_window_icon(self) -> None:
        try:
            ref = importlib.resources.files("uc").joinpath("assets").joinpath("uc.ppm")
            with importlib.resources.as_file(ref) as tmp:
                photo = PhotoImage(file=str(tmp))
            self.root.iconphoto(True, photo)
            # Keep a reference: Tk garbage-collects the icon otherwise.
            self._icon_photo = photo
        except Exception:
            self._icon_photo = None


def run_gui() -> int:
    """Create and run the GUI. Returns a process exit code."""
    try:
        matrix = load_default_matrix()
    except UCError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code
    root: Tk | None = None
    drag_and_drop = False
    try:
        from tkinterdnd2 import TkinterDnD

        root = TkinterDnD.Tk()
        drag_and_drop = True
    except ImportError:
        root = None
    except Exception:
        root = None  # dnd root unusable (e.g. headless); fall back to plain Tk
    if root is None:
        try:
            root = Tk()
            drag_and_drop = False
        except Exception as exc:  # tkinter.TclError and friends on headless systems
            print(
                f"error: cannot open a display for the GUI ({exc}). "
                "Use the CLI instead (uc --help).",
                file=sys.stderr,
            )
            return 1
    root.title(f"Universal Converter {__version__}")
    root.geometry("880x760")
    root.minsize(740, 580)
    ConverterGUI(root, matrix, drag_and_drop=drag_and_drop)
    root.mainloop()
    return 0
