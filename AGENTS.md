# AGENTS.md

## Cursor Cloud specific instructions

This repository is a **single Python package** (`ilala-amana` / SuperSub Agency Agent) with a CLI and an optional local browser command deck. No databases, Docker services, or external provider APIs are required for local development.

### Services

| Component | Role | How to run |
|-----------|------|------------|
| SuperSub CLI | Routes missions in-process | `python3 -m supersub_agency "<mission>"` or `supersub "<mission>"` |
| 4D Command Deck | Browser UI (WebGL + glass desktop) | `python3 -m supersub_agency --desktop` → http://127.0.0.1:8765/ |
| Unit tests | Verification (not a daemon) | `python3 -m unittest discover -s tests` |

The CLI runs in-process. The optional desktop server binds to loopback port 8765 by default (`--port 0` chooses a free port). Provider lanes (OpenClaw, Hermes, etc.) are in-process stubs only.

### Standard commands

See `README.md` for full examples. Quick reference:

- **Install (editable):** `pip install -e .` (Python ≥3.11)
- **Tests:** `python3 -m unittest discover -s tests`
- **UI behavior fixtures:** `npm ci --ignore-scripts && npm test` (Node ≥22; development only)
- **Real browser proof:** `python3 -m pip install -r tests/requirements-browser.txt`, `python3 -m playwright install chromium`, then `python3 tests/browser_desktop.py`
- **Visual desktop:** `python3 -m supersub_agency --desktop`
- **Run agent:** `python3 -m supersub_agency "your mission" --budget 250`
- **JSON output:** add `--json`
- **List lanes:** `python3 -m supersub_agency --capabilities`

### Notes for cloud agents

- **Lint:** No Ruff/Flake8/mypy config in the repo; rely on unit tests for validation.
- **`supersub` on PATH:** After `pip install -e .`, the console script may land in `~/.local/bin`. Prefer `python3 -m supersub_agency` if `supersub` is not found.
- **Renderer:** Continue the command deck's single Three.js r170 renderer. Its pinned module and license live in `static/desktop/vendor`; retain the manifest hashes and LF bytes when updating packaging.
- **Browser evidence:** DOM/API fixtures do not prove CSS geometry or real WebGL. The desktop workflow checks keyboard, touch at 390px and 320px, reduced motion, graphics fallback, local planner output, and one retained graphics context. Inspect its report and screenshots before declaring browser acceptance.
