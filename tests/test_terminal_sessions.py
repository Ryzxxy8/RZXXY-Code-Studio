"""Regression coverage for terminal tickets, locked routes and sandbox policy."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import terminal_sessions as sessions
from app.config import settings
from app.db import connect, init_db
from worker import terminal


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "terminal.sqlite"))
    init_db()
    sessions.init_terminal_sessions()
    sessions.init_terminal_sessions()
    with closing(connect()) as db, db:
        for account in (1, 2):
            db.execute(
                "INSERT INTO users(id,email,password_hash) VALUES(?,?,?)",
                (account, f"dummy{account}@example.invalid", "not-a-real-password-hash"),
            )
    return 1, 2


def test_hash_owner_and_replay(accounts):
    owner, other = accounts
    ticket = sessions.issue_terminal_ticket(owner)
    with closing(connect()) as db:
        row = db.execute("SELECT ticket_hash FROM terminal_tickets").fetchone()
        assert row["ticket_hash"] == sha256(ticket.encode("ascii")).hexdigest()
        assert row["ticket_hash"] != ticket
    assert not sessions.consume_terminal_ticket(other, ticket)
    assert sessions.consume_terminal_ticket(owner, ticket)
    assert not sessions.consume_terminal_ticket(owner, ticket)


def test_concurrent_consume_once(accounts):
    owner, _ = accounts
    ticket = sessions.issue_terminal_ticket(owner)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(
            lambda _: sessions.consume_terminal_ticket(owner, ticket), range(8)
        ))
    assert sum(results) == 1


def test_replaced_and_revoked(accounts):
    owner, _ = accounts
    old = sessions.issue_terminal_ticket(owner)
    new = sessions.issue_terminal_ticket(owner)
    assert old != new
    assert not sessions.consume_terminal_ticket(owner, old)
    sessions.revoke_terminal_tickets(owner)
    assert not sessions.consume_terminal_ticket(owner, new)


def test_expiry_boundary(accounts, monkeypatch):
    owner, _ = accounts
    monkeypatch.setattr(sessions.time, "time", lambda: 1000)
    ticket = sessions.issue_terminal_ticket(owner)
    monkeypatch.setattr(sessions.time, "time", lambda: 1060)
    assert not sessions.consume_terminal_ticket(owner, ticket)
    with closing(connect()) as db:
        assert db.execute("SELECT COUNT(*) FROM terminal_tickets").fetchone()[0] == 0


def test_account_delete_cascades(accounts):
    owner, _ = accounts
    ticket = sessions.issue_terminal_ticket(owner)
    with closing(connect()) as db, db:
        db.execute("DELETE FROM users WHERE id=?", (owner,))
    assert not sessions.consume_terminal_ticket(owner, ticket)


@pytest.mark.parametrize("bad", ["", "x" * 500, "é" * 43, None])
def test_invalid_ticket(accounts, bad):
    assert not sessions.consume_terminal_ticket(accounts[0], bad)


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
