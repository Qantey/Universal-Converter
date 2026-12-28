Add a new conversion to the Universal Converter matrix.

Follow these steps exactly:

1. Read `src/uc/data/conversions.json`. Understand the entry schema:
   `from`, `to`, `backend`, `args` (list of command template strings with
   placeholders `{input}`, `{output}`, `{outdir}`, `{target_ext}`), `lossy`
   (true/false/null), `note`. Check the `backends` section for available
   backends and their detection rules.
2. If `research/file-type-conversions.md` exists locally, consult it for
   the conversion target, fidelity expectations, and tooling notes.
3. Add the entry to the `conversions` array. Prefer stream-copy/remux
   arguments when the container swap is enough (fastest path). Set
   `lossy` honestly: true for re-encodes to lossy codecs, false for
   remux/lossless, null for approximate conversions.
4. If a new backend is required: add a `backends` entry with `binaries`
   (detection order matters — most specific first), `label`, `install`
   (display string), `installer` (per-OS package-manager commands), and a
   `verify` block whenever the binary name could collide with a system
   tool (e.g. Windows `convert.exe`). Add `speed_remux` only for
   media backends that support stream copy.
5. Validate the JSON loads: `python -c "from uc.matrix import load_default_matrix; load_default_matrix()"`.
6. Run the full gate: `ruff check . && ruff format . && mypy && pytest`.
   All must pass.
7. Add a CHANGELOG.md entry under `[Unreleased]`.

Do not hardcode conversions in Python. Do not commit or push unless the
user explicitly asks.