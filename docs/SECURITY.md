# Security and deployment notes

- User passwords are stored as PBKDF2-HMAC-SHA256 hashes with per-user random salts.
- Sessions are signed, expire, and are stored in HttpOnly cookies with SameSite=Strict.
- Set RZXXY_SESSION_SECRET to a long, stable random secret in production. The development default is regenerated at process start.
- Set RZXXY_COOKIE_SECURE=true behind HTTPS.
- Registration can be disabled with RZXXY_ALLOW_REGISTRATION=false.
- Projects and files are scoped to the authenticated user. File paths reject traversal segments.
- AI keys remain server-side; never expose them in browser JavaScript or commit them.
- Configure provider URL and model explicitly. AI calls are disabled until key and model are set.
- Add rate limiting, email verification, password reset, audit logging, backups, CSRF token protection, and managed secret storage before public production use.
- The Docker code runner is still opt-in and must be hardened before exposing execution to untrusted users.
