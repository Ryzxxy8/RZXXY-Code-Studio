"""Regression coverage for bound terminal tickets, locked routes and sandbox policy."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import terminal_sessions as sessions
from app.config import settings
from app.db import connect, init_db
from app.security import issue_session, revoke_session, revoke_user_sessions
from worker import terminal


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "terminal.sqlite"))
    monkeypatch.setattr(settings, "session_ttl_hours", 24)
    monkeypatch.setattr(sessions.time, "time", lambda: 1000)
    init_db()
    sessions.init_terminal_sessions()
    sessions.init_terminal_sessions()
    with closing(connect()) as db, db:
        for account in (1, 2):
            db.execute(
                "INSERT INTO users(id,email,password_hash) VALUES(?,?,?)",
                (account, f"dummy{account}@example.invalid", "not-a-real-password-hash"),
            )
        db.executemany("INSERT INTO projects(id,user_id,name) VALUES(?,?,?)", (
            (11, 1, "dummy-owner-project"), (12, 1, "dummy-second-project"),
            (21, 2, "dummy-other-project"),
        ))
    # Isolated temporary database; sessions are generated only for these dummy users.
    return SimpleNamespace(
        owner=1, other=2, project=11, second_project=12, other_project=21,
        login=issue_session(1), second_login=issue_session(1), other_login=issue_session(2),
    )


def _issue(a):
    return sessions.issue_terminal_ticket(a.owner, session_token=a.login, project_id=a.project)


def _consume(a, ticket):
    return sessions.consume_terminal_ticket(
        a.owner, ticket, session_token=a.login, project_id=a.project
    )


def _ticket_count():
    with closing(connect()) as db:
        return db.execute("SELECT COUNT(*) FROM terminal_tickets").fetchone()[0]


def test_hash_owner_session_project_and_replay(accounts):
    a = accounts
    ticket = _issue(a)
    with closing(connect()) as db:
        row = db.execute("SELECT * FROM terminal_tickets").fetchone()
        assert row["ticket_hash"] == sha256(ticket.encode("ascii")).hexdigest()
        assert row["ticket_hash"] != ticket
        assert row["session_hash"] == sha256(a.login.encode("ascii")).hexdigest()
        assert row["session_hash"] != a.login
        assert row["project_id"] == a.project
    assert not sessions.consume_terminal_ticket(
        a.other, ticket, session_token=a.other_login, project_id=a.other_project
    )
    assert not sessions.consume_terminal_ticket(
        a.owner, ticket, session_token=a.second_login, project_id=a.project
    )
    assert not sessions.consume_terminal_ticket(
        a.owner, ticket, session_token=a.login, project_id=a.second_project
    )
    assert not sessions.consume_terminal_ticket(
        a.owner, ticket, session_token=a.other_login, project_id=a.project
    )
    assert _ticket_count() == 1
    assert _consume(a, ticket)
    assert not _consume(a, ticket)


def test_concurrent_consume_once(accounts):
    ticket = _issue(accounts)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: _consume(accounts, ticket), range(8)))
    assert sum(results) == 1


def test_replaced_across_sessions_and_explicitly_revoked(accounts):
    a = accounts
    old = _issue(a)
    new = sessions.issue_terminal_ticket(
        a.owner, session_token=a.second_login, project_id=a.second_project
    )
    assert old != new
    assert not _consume(a, old)
    assert _ticket_count() == 1
    sessions.revoke_terminal_tickets(a.owner)
    assert not sessions.consume_terminal_ticket(
        a.owner, new, session_token=a.second_login, project_id=a.second_project
    )


def test_expiry_boundary(accounts, monkeypatch):
    ticket = _issue(accounts)
    monkeypatch.setattr(sessions.time, "time", lambda: 1060)
    assert not _consume(accounts, ticket)
    assert _ticket_count() == 0


def test_ticket_capped_at_login_expiry(accounts, monkeypatch):
    a = accounts
    with closing(connect()) as db, db:
        db.execute("UPDATE sessions SET expires=? WHERE token_hash=?",
                   (1005, sha256(a.login.encode("ascii")).hexdigest()))
    ticket = _issue(a)
    with closing(connect()) as db:
        assert db.execute("SELECT expires FROM terminal_tickets").fetchone()[0] == 1005
    monkeypatch.setattr(sessions.time, "time", lambda: 1005)
    assert not _consume(a, ticket)
    assert _ticket_count() == 0
    with pytest.raises(sessions.TerminalAuthorizationDenied):
        _issue(a)


def test_session_expiry_rechecked_at_consumption(accounts):
    a = accounts
    ticket = _issue(a)
    with closing(connect()) as db, db:
        db.execute("UPDATE sessions SET expires=? WHERE token_hash=?",
                   (1000, sha256(a.login.encode("ascii")).hexdigest()))
    assert not _consume(a, ticket)


def test_logout_invalidation_cascades(accounts):
    a = accounts
    ticket = _issue(a)
    # This is the existing logout primitive; no explicit ticket-revoke call.
    revoke_session(a.login)
    assert _ticket_count() == 0
    assert not _consume(a, ticket)
    with pytest.raises(sessions.TerminalAuthorizationDenied):
        _issue(a)
    assert sessions.issue_terminal_ticket(
        a.owner, session_token=a.second_login, project_id=a.project
    )


def test_all_login_sessions_revoked(accounts):
    a = accounts
    ticket = _issue(a)
    revoke_user_sessions(a.owner)
    assert _ticket_count() == 0
    assert not _consume(a, ticket)
    with pytest.raises(sessions.TerminalAuthorizationDenied):
        sessions.issue_terminal_ticket(a.owner, session_token=a.second_login, project_id=a.project)


def test_project_delete_cascades(accounts):
    a = accounts
    ticket = _issue(a)
    with closing(connect()) as db, db:
        db.execute("DELETE FROM projects WHERE id=?", (a.project,))
    assert _ticket_count() == 0
    assert not _consume(a, ticket)
    with pytest.raises(sessions.TerminalAuthorizationDenied):
        _issue(a)


def test_project_ownership_rechecked(accounts):
    a = accounts
    ticket = _issue(a)
    with closing(connect()) as db, db:
        db.execute("UPDATE projects SET user_id=? WHERE id=?", (a.other, a.project))
    assert not _consume(a, ticket)
    with pytest.raises(sessions.TerminalAuthorizationDenied):
        _issue(a)


def test_account_delete_cascades(accounts):
    a = accounts
    ticket = _issue(a)
    with closing(connect()) as db, db:
        db.execute("DELETE FROM users WHERE id=?", (a.owner,))
    assert _ticket_count() == 0
    assert not _consume(a, ticket)


def test_unauthorized_context_denied_without_replacing_ticket(accounts):
    a = accounts
    ticket = _issue(a)
    for user, login, project in (
        (a.owner, a.login, a.other_project),
        (a.owner, a.other_login, a.project),
        (a.other, a.login, a.project),
        (a.owner, a.login, 9999),
        (a.owner, "x" * 64, a.project),
        (a.owner, "", a.project),
        (True, a.login, a.project),
        (a.owner, a.login, 2**64),
    ):
        with pytest.raises(sessions.TerminalAuthorizationDenied):
            sessions.issue_terminal_ticket(user, session_token=login, project_id=project)
        assert not sessions.consume_terminal_ticket(
            user, ticket, session_token=login, project_id=project
        )
    assert _consume(a, ticket)


@pytest.mark.parametrize("bad", ["", "x" * 500, "é" * 43, None, "!" * 43])
def test_invalid_ticket(accounts, bad):
    assert not _consume(accounts, bad)


def test_legacy_unbound_tickets_invalidated(accounts):
    a = accounts
    # Simulate the old Phase 7 schema; migration must discard all unbound tickets.
    legacy = "a" * 43
    with closing(connect()) as db, db:
        db.execute("DROP TABLE terminal_tickets")
        db.execute("""
            CREATE TABLE terminal_tickets (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                ticket_hash TEXT NOT NULL UNIQUE,
                expires INTEGER NOT NULL
            )
        """)
        db.execute("INSERT INTO terminal_tickets VALUES(?,?,?)",
                   (a.owner, sha256(legacy.encode("ascii")).hexdigest(), 2000))
    sessions.init_terminal_sessions()
    sessions.init_terminal_sessions()
    assert _ticket_count() == 0
    assert not _consume(a, legacy)
    assert _consume(a, _issue(a))


def test_unbound_legacy_call_signature_denied(accounts):
    with pytest.raises(TypeError):
        sessions.issue_terminal_ticket(accounts.owner)
    with pytest.raises(TypeError):
        sessions.consume_terminal_ticket(accounts.owner, "a" * 43)


@pytest.fixture
def terminal_config(monkeypatch):
    image = "example.invalid/dummy-image@sha256:" + "0" * 64
    monkeypatch.setenv("RZXXY_IMAGE_STANDARD", image)
    monkeypatch.setattr(terminal, "is_quarantined", lambda: False)
    monkeypatch.setattr(terminal, "runtime_args", lambda: ["--runtime", "kata"])
    return image


def test_plan_is_hardened(terminal_config):
    plan = terminal.prepare_terminal()
    argv = plan.argv
    assert argv[:4] == ("docker", "run", "--runtime", "kata")
    assert argv[-1] == terminal_config
    assert plan.name.startswith("rzxxy-job-")
    assert argv[argv.index("--name") + 1] == plan.name
    assert plan.name != terminal.prepare_terminal().name
    for flag, value in (
        ("--network", "none"), ("--ipc", "none"), ("--cap-drop", "ALL"),
        ("--user", "65534:65534"), ("--security-opt", "no-new-privileges"),
        ("--memory", "128m"), ("--memory-swap", "128m"), ("--cpus", "0.5"),
        ("--pids-limit", "32"), ("--pull", "never"), ("--log-driver", "none"),
        ("--label", "io.rzxxy.managed=execution"), ("--entrypoint", "/bin/sh"),
    ):
        assert argv[argv.index(flag) + 1] == value
    assert "--read-only" in argv
    assert "nofile=64:64" in argv and "core=0:0" in argv
    assert "--privileged" not in argv and "--volume" not in argv and "-v" not in argv


@pytest.mark.parametrize("bad", ["", "python:latest", "--evil@sha256:" + "0" * 64,
                                "x@sha256:" + "z" * 64])
def test_unpinned_or_option_image_denied(terminal_config, monkeypatch, bad):
    monkeypatch.setenv("RZXXY_IMAGE_STANDARD", bad)
    with pytest.raises(terminal.TerminalUnavailable):
        terminal.prepare_terminal()


def test_no_runtime_fallback(terminal_config, monkeypatch):
    monkeypatch.setattr(terminal, "runtime_args", lambda: [])
    with pytest.raises(terminal.TerminalUnavailable):
        terminal.prepare_terminal()


def test_runtime_unavailable(terminal_config, monkeypatch):
    def unavailable():
        raise terminal.RuntimeUnavailable()
    monkeypatch.setattr(terminal, "runtime_args", unavailable)
    with pytest.raises(terminal.TerminalUnavailable):
        terminal.prepare_terminal()


def test_quarantine_denies_plan(terminal_config, monkeypatch):
    monkeypatch.setattr(terminal, "is_quarantined", lambda: True)
    with pytest.raises(terminal.TerminalUnavailable):
        terminal.prepare_terminal()


def test_open_terminal_always_denied(terminal_config):
    with pytest.raises(terminal.TerminalUnavailable):
        terminal.open_terminal()


def test_mounted_public_routes_remain_locked(monkeypatch):
    from app import main, limits
    from app.security import current_user

    monkeypatch.setattr(settings, "production", False)
    monkeypatch.setattr(limits, "consume", lambda *args: True)
    monkeypatch.setitem(main.app.dependency_overrides, main.user, lambda: {"id": 1})
    monkeypatch.setitem(main.app.dependency_overrides, current_user, lambda: {"id": 1})
    # No session cookie or real credentials: dependency overrides are test-only.
    client = TestClient(main.app)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/terminal/ws"):
            pass
    assert client.get("/api/terminal/capabilities").json() == {
        "interactive": False, "package_install": False
    }
    for path in ("/api/run", "/api/execution/run"):
        assert client.post(path, json={"code": "print(1)"}).status_code == 503
    assert client.post("/api/terminal/packages", json={
        "name": "dummy-package", "version": "1.0"
    }).status_code == 503


@pytest.mark.parametrize("context", ["owner", "other_project", "other_account",
                                     "other_session", "expired", "revoked"])
def test_real_cookie_and_project_ticket_never_unlock_socket(accounts, monkeypatch, context):
    from fastapi import FastAPI
    from app import terminal as api
    from app.security import current_user

    a = accounts
    monkeypatch.setattr(settings, "public_origin", "https://studio.example.invalid")
    ticket = _issue(a)
    login, project, user_id = a.login, a.project, a.owner
    if context == "other_project":
        project = a.other_project
    elif context == "other_account":
        login, user_id = a.other_login, a.other
    elif context == "other_session":
        login = a.second_login
    elif context == "expired":
        monkeypatch.setattr(sessions.time, "time", lambda: 1000 + 24 * 3600)
    elif context == "revoked":
        revoke_session(login)

    application = FastAPI()
    application.include_router(api.router)
    client = TestClient(application, base_url="https://studio.example.invalid")
    client.cookies.set("rzxxy_session", login)
    calls = []
    def observed_auth(socket):
        calls.append(True)
        return current_user(socket)
    monkeypatch.setattr(api, "current_user", observed_auth)
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/api/terminal/ws", headers={
            "origin": "https://studio.example.invalid"
        }, params={"project_id": project}):
            pytest.fail("Public terminal must never accept")
    assert exc.value.code == 1008
    assert calls == [True]

    live = context not in ("expired", "revoked")
    assert client.get("/api/terminal/capabilities").status_code == (200 if live else 401)
    assert client.post("/api/terminal/packages", json={
        "name": "dummy-package", "version": "1.0"
    }).status_code == (503 if live else 401)
    # Internal ticket validation is separate from the permanently locked socket.
    assert sessions.consume_terminal_ticket(
        user_id, ticket, session_token=login, project_id=project
    ) == (context == "owner")
    if context in ("other_project", "other_account", "other_session"):
        assert _consume(a, ticket)
