# Architecture

- Browser: lightweight editor shell and file explorer.
- API: FastAPI endpoints for health, workspace file operations, and code execution.
- Workspace: path traversal checks and bounded file reads.
- Runner: opt-in Docker container with no network, read-only root, dropped capabilities, non-root UID, and resource/time limits.
- AI: not enabled until a server-side model provider and secret management are configured.

Treat submitted code as untrusted. Do not expose this service publicly without authentication, per-user workspaces, rate limits, audit logging, and hardened isolation. Docker alone is not a complete multi-tenant sandbox.
