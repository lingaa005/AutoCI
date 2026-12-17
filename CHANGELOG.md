# Changelog

All notable changes to **AutoCI** are documented in this file.

## [1.0.1] - 2026-12-17

### Fixed
* **Source completeness:** Fixed `.gitignore` (`env/` -> `/env/`) so `src/autoci/env/venv_manager.py` is tracked in Git.
* **HTML report security:** Enabled Jinja2 `autoescape=True` in both pipeline and standalone test HTML reports to prevent raw HTML/XSS injection from logs.
* **Portable report history:** Stored HTML report paths relative to the project root in `.autoci/history.db` (with backwards compatibility for existing absolute paths).
* **Secret redaction:** Masked database URI passwords and common key/token values before saving test/stage logs.
* **TOML & AST resilience:** Replaced regex `pyproject.toml` parsing with Python 3.11+ stdlib `tomllib` and hardened AST import scanning against syntax errors.
* **Dual-manifest containers:** Updated Flask and FastAPI Containerfile templates to support both `requirements.txt` and `pyproject.toml` and pinned `ghcr.io/astral-sh/uv:0.5`.
* **Graceful interruption:** Handled `Ctrl+C` (`KeyboardInterrupt`) cleanly with exit code `130`.
* **Docs & metadata consistency:** Standardized pipeline wording to 6 stages, minimum Python version to 3.11+, fixed README links/flags, and removed unused duplicate installer files.

### Added
* Automated `pytest` test suite (`tests/test_core.py`, `tests/test_cli.py`).
* GitHub Actions CI workflow (`.github/workflows/ci.yml`) running on Windows across Python 3.11 and 3.12.
* Automated `pytest` gate, `-pdbtype none`, and `SHA256SUMS.txt` checksum generation in `build_release.ps1`.

## [1.0.0] - 2026-12-16
* Initial public release with 6-stage CI/CD pipeline, hybrid testing, SQLite history, HTML dashboards, container lifecycle commands, and Windows MSI installer.