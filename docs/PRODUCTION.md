# Production staging
Build: docker build -t rzxxy .
Run behind an HTTPS reverse proxy, with a persistent /data volume and environment variables RZXXY_PRODUCTION=true, RZXXY_PUBLIC_ORIGIN=https://your-domain, RZXXY_COOKIE_SECURE=true, RZXXY_SESSION_SECRET (random 48+ characters), RZXXY_ALLOW_REGISTRATION=false after creating initial accounts.
Set RZXXY_AI_API_KEY and RZXXY_AI_MODEL to a supported provider model. Never commit keys. Configure provider budget limits and gateway rate limits for auth and AI.
Keep RZXXY_ENABLE_DOCKER_RUNNER=false in production; do not mount Docker socket into the web container. A separately isolated execution service is required before public code execution.
Back up SQLite using its backup API. Test restore, TLS, rate limits, dependency scanning and load before public deployment.
Existing sessions are invalidated by migration. No live deployment or provider credentials are included.
