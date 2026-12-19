# Roadmap

## Foundation
- [x] FastAPI backend and health endpoint
- [x] Monaco editor and Python syntax checking
- [x] Isolated runner adapter (opt-in)

## v0.3 account and project foundation
- [x] Registration and login
- [x] Signed expiring HttpOnly sessions
- [x] Per-user project ownership
- [x] Project file CRUD
- [x] Server-side AI provider adapter
- [ ] Rate limiting and CSRF tokens
- [ ] Email verification and password reset
- [ ] Project rename and archive
- [ ] AI streaming and editor-context actions
- [ ] Per-user quotas and admin controls

## Production gate
Do not deploy publicly until HTTPS, stable session secret, rate limits, CSRF protection, email verification, backups, and hardened code execution are configured.
