# RZXXY Code Studio Pro

A self-hosted Python coding studio with a browser editor, project workspace, secure-by-default execution adapter, and an extensible AI integration point.

## Status
Foundation release under active development. The editor and API are available locally. Code execution requires Docker and runs in an isolated container. AI completion is disabled until a provider is configured.

## Features
- Browser editor with Python syntax highlighting
- FastAPI backend and health endpoint
- Workspace file listing, reading, and writing with path traversal protection
- Docker-based Python execution adapter (network disabled, read-only root filesystem, resource and time limits)
- AI assistant integration point (disabled until configured)
- Pytest starter suite and GitHub Actions CI

## Requirements
- Python 3.11+
- Docker Engine (only for code execution)
- Modern browser

## Quick start
    python -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    uvicorn app.main:app --reload

Open http://127.0.0.1:8000.

## Workspace
By default, projects are stored in ./workspace. Set RZXXY_WORKSPACE to change it.

## Execution safety
Submitted code is untrusted. The runner uses a disposable Docker container with no network, a read-only container filesystem, a temporary writable work directory, memory/CPU/PID limits, and a timeout. Do not expose this service publicly without authentication, rate limiting, reverse-proxy controls, and a hardened container runtime. Docker isolation is not a substitute for a full multi-tenant sandbox.

## AI provider
AI features are not active by default. Configure a provider adapter and secret server-side before enabling model calls. Never put API keys in frontend code or commit secrets.

## Tests
    pytest

See docs/ROADMAP.md and docs/ARCHITECTURE.md.
