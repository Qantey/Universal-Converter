Run the full verification suite for Universal Converter and report results.

1. Ensure a virtualenv exists (`.venv`); create it if missing and install
   dev dependencies: `python -m pip install -e ".[dev]"`.
2. Run each gate separately and record pass/fail:
   - `ruff check .`
   - `ruff format --check .`
   - `mypy`
   - `pytest`
3. Smoke-test the CLI:
   - `uc tools`
   - `uc capabilities` (must be valid JSON)
   - `uc list --from jpg`
   - MCP handshake: pipe one `initialize` JSON-RPC line into `uc mcp`
     and confirm a response comes back.
4. Report: per-step pass/fail, and for any failure the relevant output
   tail. Do not fix anything unless asked; just report.