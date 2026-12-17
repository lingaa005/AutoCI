<div align="center">

# 🚀 AutoCI

**Zero-Config, Portable CI/CD Automation CLI for Python Flask & FastAPI**

[![Version](https://img.shields.io/badge/version-1.0.1-6366f1?style=for-the-badge)](https://github.com/lingaa005/AutoCI/releases)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776ab?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![Container](https://img.shields.io/badge/Podman%20%7C%20Docker-Ready-892ca0?style=for-the-badge&logo=podman&logoColor=white)](https://podman.io)
[![Platform](https://img.shields.io/badge/Windows-x64%20MSI-0078d6?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/lingaa005/AutoCI/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-10b981?style=for-the-badge)](LICENSE)

*From raw source code to tested, migrated, containerized, and live-deployed services — in a single command.*

[📥 Download MSI Installer](https://github.com/lingaa005/AutoCI/releases) • [📘 User Guide (PDF)](AutoCI_User_Guide.pdf) • [📝 Changelog](CHANGELOG.md)

</div>

---

## ✨ What is AutoCI?

**AutoCI** is a standalone, zero-configuration CLI tool that brings a complete local-to-production CI/CD pipeline to **Flask** and **FastAPI** projects without complex YAML pipelines, cloud runners, or manual boilerplate.

### 🔥 Key Highlights

* 🔍 **Zero-Config Detection** — AST-scans Flask/FastAPI entrypoints, `requirements.txt` / `pyproject.toml` (via stdlib `tomllib`), migration folders, and test suites.
* ⚡ **Smart Dependency Caching** — Uses `uv` (with `venv`/`pip` fallback) and SHA-256 hashing to skip redundant installs.
* 🗄️ **Interactive DB & Migrations** — Loads `.env` credentials or prompts interactively, pings the database, redacts secrets from logs, and runs Alembic / Flask-Migrate.
* 🧪 **Hybrid Test Runner** — Executes `pytest` suites **and** custom `requests`/`httpx` live API scripts against a managed background server.
* 📦 **Offline-Safe Container Packing** — Auto-generates pinned `uv`-powered Containerfiles (supporting both `requirements.txt` and `pyproject.toml`) and `.dockerignore`/`.containerignore`, builds locally, and deploys with `--pull=never`.
* 📊 **Rich CLI & Interactive HTML Reports** — Tracks every `up` and `test` run in SQLite (`.autoci/history.db`) with portable relative report paths and XSS-safe autoescaped HTML dashboards.
* 💿 **Distributable Windows MSI** — Ships as a self-contained `AutoCI-1.0.1-Setup.msi` installer with automatic System `PATH` registration, clean uninstall support, and SHA-256 release checksums.

---

## 🔄 The 6-Stage Pipeline (`autoci up`)

| Stage | Name | What It Does |
| :---: | :--- | :--- |
| **1** | 🔍 **Detect** | Identifies framework (`flask` / `fastapi`), app entrypoint, tests, and migration setup. |
| **2** | 🐍 **Env & Build** | Creates `.venv` and syncs dependencies using `uv`/`pip` with SHA-256 cache checks. |
| **3** | 🗄️ **DB & Migrate** | Resolves DB credentials (`.env` or CLI prompt), pings DB, and runs `alembic` / `flask db upgrade`. |
| **4** | 🧪 **Test Suite** | Runs `pytest` unit/API tests and custom `requests` endpoint tests against a live server. |
| **5** | 📦 **Pack** | Ensures `.dockerignore`/`.containerignore` & `Containerfile`, then builds the OCI image locally. |
| **6** | 🚀 **Deploy** | Replaces any existing container cleanly, starts the app detached with `--pull=never`, and checks `/health`. |

---

## 📋 System Requirements

| Requirement | Purpose | Status |
| :--- | :--- | :---: |
| **Windows 10 / 11 (64-bit)** | Supported OS for `AutoCI-1.0.1-Setup.msi` | Required |
| **Python 3.11+** | Creating target project `.venv` environments | Required |
| **Podman or Docker** | Building images (`pack`) and running containers (`deploy`, `up`) | Required for Containers |
| **Git** | Automatic commit-SHA image tagging | Recommended |
| **uv** | 5–10× faster virtual environments & container builds | Optional |

---

## 💿 Installation

### Option 1: Windows Installer (Recommended)
1. Download **`AutoCI-1.0.1-Setup.msi`** (and optionally verify against `SHA256SUMS.txt`) from [GitHub Releases](https://github.com/lingaa005/AutoCI/releases).
2. Double-click the installer (`C:\Program Files\AutoCI` is automatically added to System `PATH`).
3. Open a **new** PowerShell or Command Prompt window and verify:
   ```powershell
   autoci version
   autoci doctor
   ```

### Option 2: Install from Source
```powershell
git clone https://github.com/lingaa005/AutoCI.git
cd AutoCI
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
autoci doctor
```

---

## ⚡ Quick Start

```powershell
# 1. Check local tools (Python, uv, Git, Podman/Docker)
autoci doctor

# 2. Run the full 6-stage pipeline and open the HTML dashboard
autoci up . --open

# 3. Check container & image status
autoci status .

# 4. Run standalone tests & open the HTML test report
autoci test . --open

# 5. Stop the live container & reclaim disk space
autoci stop .
autoci clearenv . --caches -y
```

---

## 🛠️ Complete CLI Command Reference

### 🚀 Pipeline & Initialization
| Command | Key Flags | Description |
| :--- | :--- | :--- |
| `autoci up [path]` | `--engine`, `--no-deploy`, `--skip-db`, `--open` | Run the full 6-stage CI/CD pipeline + HTML dashboard. |
| `autoci init [path]` | `--force` (`-f`) | Auto-detect stack and generate `autoci.yaml`. |
| `autoci doctor` | — | Verify Python, `uv`, Git, Podman, and Docker availability. |
| `autoci version` | — | Display installed AutoCI version (`v1.0.1`). |

### 🐍 Environment & Database
| Command | Key Flags | Description |
| :--- | :--- | :--- |
| `autoci env [path]` | `--manager` | Create `.venv` and install dependencies. |
| `autoci setenv [path]` | `--manager`, `--force` (`-f`) | Standalone `.venv` setup & dependency sync (bypasses full pipeline). |
| `autoci clearenv [path]` | `--caches`, `--yes` (`-y`) | Delete `.venv` and Python caches to free disk space. |
| `autoci migrate [path]` | `--reconfigure-db` | Resolve DB credentials (`.env` or prompt), ping DB, and run migrations. |

### 🧪 Testing & Reports
| Command | Key Flags | Description |
| :--- | :--- | :--- |
| `autoci test [path]` | `--only-custom`, `--html/--no-html`, `--open` | Run `pytest` + custom `requests` tests, save to history, generate HTML test report. |
| `autoci history [path]` | `--limit`, `--type all\|pipeline\|test` | List all past `up` and `test` runs with Run IDs and report files. |
| `autoci report [path]` | `--id <RUN_ID>`, `--cli`, `--open/--no-open` | View detailed CLI stage/test logs and/or open any past HTML report. |

### 📦 Containers & Deployment
| Command | Key Flags | Description |
| :--- | :--- | :--- |
| `autoci pack [path]` | `--engine`, `--tag` | Generate `Containerfile` (if missing) and build local OCI image. |
| `autoci deploy [path]` | `--engine`, `--port`, `--tag`, `--test-live` | Deploy local image live (`--pull=never`, auto-builds if missing) + optional live tests. |
| `autoci status [path]` | `--engine` | Inspect current container state (`RUNNING`/`EXITED`/`MISSING`) and local image status. |
| `autoci stop [path]` | `--engine` | Safely stop and remove the project's live container. |
| `autoci rmi [path]` | `--engine`, `--tag`, `--force` (`-f`) | Delete the project's local Podman/Docker image. |

---

## 🏗️ Building the Distributable Release (`.exe` + `.msi`)

To run the test suite and compile `autoci.exe`, `AutoCI-1.0.1-Setup.msi`, and `SHA256SUMS.txt`:

```powershell
.\build_release.ps1
```

Outputs are created in `dist/`:
* `dist\autoci.exe` — Standalone portable executable.
* `dist\AutoCI-1.0.1-Setup.msi` — Self-contained Windows installer & uninstaller.
* `dist\SHA256SUMS.txt` — SHA-256 verification checksums for release artifacts.

---

## 📄 License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

---

<div align="center">

**Crafted with ❤️ by Kasilingam M**

</div>