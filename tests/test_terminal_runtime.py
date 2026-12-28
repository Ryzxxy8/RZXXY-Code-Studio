"""Internal terminal supervision tests; Docker/Kata live probe is opt-in."""
import subprocess
import sys
import threading
from types import SimpleNamespace
import os

import pytest

from worker import terminal


@pytest.fixture
def supervisor(monkeypatch):
    from worker import main

    state = SimpleNamespace(created=[], removed=[], quarantined=[], children=[])
    plan = terminal.TerminalPlan("rzxxy-job-dummy", (
        "docker", "run", "--runtime", "kata", "--rm", "--name", "rzxxy-job-dummy",
        "example.invalid/dummy@sha256:" + "0" * 64,
    ))
    monkeypatch.setattr(main, "admission", threading.Lock())
    monkeypatch.setattr(main, "slots", threading.BoundedSemaphore(1))
    monkeypatch.setattr(main, "cleanup_job", lambda name: state.removed.append(name))
    monkeypatch.setattr(main, "isolate_failure", lambda name: state.quarantined.append(name))
    monkeypatch.setattr(terminal, "is_quarantined", lambda: bool(state.quarantined))
    monkeypatch.setattr(terminal, "prepare_terminal", lambda: plan)
    monkeypatch.setattr(terminal, "_create_terminal", lambda p: state.created.append(p.name))

    def attach(code):
        def launch(p, slave):
            # Local dummy child exercises the real OS PTY; never runs a user command.
            child = subprocess.Popen(
                [sys.executable, "-u", "-c", code], stdin=slave, stdout=slave,
                stderr=slave, close_fds=True, start_new_session=True,
            )
            state.children.append(child)
            return child
        monkeypatch.setattr(terminal, "_attach_terminal", launch)

    state.attach = attach
    state.main = main
    state.plan = plan
    yield state
    for child in state.children:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=5)


def _assert_clean(state):
    assert state.created == [state.plan.name]
    assert state.removed == [state.plan.name]
    assert all(child.poll() is not None for child in state.children)
    assert state.main.slots.acquire(False)
    state.main.slots.release()


def test_real_pty_input_output_and_exit(supervisor):
    supervisor.attach("import os; os.write(1, os.read(0, 4096))")
    result = terminal._run_terminal_session(b"dummy-pty-data", threading.Event())
    assert result.reason == "exited"
    assert result.exit_code == 0
    assert result.output == b"dummy-pty-data"
    assert not supervisor.quarantined
    _assert_clean(supervisor)


def test_output_limit_kills_and_cleans(supervisor, monkeypatch):
    monkeypatch.setattr(terminal, "MAX_OUTPUT_BYTES", 64)
    supervisor.attach("import os,time; os.write(1,b'x'*4096); time.sleep(10)")
    result = terminal._run_terminal_session(b"", threading.Event())
    assert result.reason == "output_limit"
    assert result.output == b"x" * 64
    assert result.exit_code is None
    _assert_clean(supervisor)


def test_idle_timeout_kills_and_cleans(supervisor, monkeypatch):
    monkeypatch.setattr(terminal, "IDLE_SECONDS", 0.15)
    monkeypatch.setattr(terminal, "WALL_SECONDS", 2.0)
    supervisor.attach("import time; time.sleep(10)")
    result = terminal._run_terminal_session(b"", threading.Event())
    assert result.reason == "idle_timeout"
    _assert_clean(supervisor)


def test_wall_timeout_even_with_activity(supervisor, monkeypatch):
    monkeypatch.setattr(terminal, "WALL_SECONDS", 0.2)
    monkeypatch.setattr(terminal, "IDLE_SECONDS", 2.0)
    supervisor.attach("import os,time; exec('while True:\\n os.write(1,b\"x\"); time.sleep(0.02)')")
    result = terminal._run_terminal_session(b"", threading.Event())
    assert result.reason == "wall_timeout"
    _assert_clean(supervisor)


def test_disconnect_cleans_running_child(supervisor, monkeypatch):
    disconnected = threading.Event()
    supervisor.attach("import time; time.sleep(10)")
    launch = terminal._attach_terminal
    timer = threading.Timer(0.05, disconnected.set)
    def attach(plan, slave):
        proc = launch(plan, slave)
        timer.start()
        return proc
    monkeypatch.setattr(terminal, "_attach_terminal", attach)
    try:
        result = terminal._run_terminal_session(b"", disconnected)
    finally:
        timer.cancel()
        if timer.ident is not None:
            timer.join(timeout=2)
    assert result.reason == "disconnected"
    _assert_clean(supervisor)


def test_already_disconnected_never_creates(supervisor):
    disconnected = threading.Event()
    disconnected.set()
    assert terminal._run_terminal_session(b"", disconnected).reason == "disconnected"
    assert not supervisor.created and not supervisor.removed


def test_oversized_input_never_creates(supervisor):
    with pytest.raises(terminal.TerminalUnavailable, match="input limit"):
        terminal._run_terminal_session(b"x" * (terminal.MAX_INPUT_BYTES + 1), threading.Event())
    assert not supervisor.created and not supervisor.removed


def test_shared_admission_busy_never_creates(supervisor):
    assert supervisor.main.slots.acquire(False)
    try:
        with pytest.raises(terminal.TerminalUnavailable, match="Worker busy"):
            terminal._run_terminal_session(b"", threading.Event())
    finally:
        supervisor.main.slots.release()
    assert not supervisor.created


def test_quarantine_denies_admission(supervisor):
    supervisor.quarantined.append("dummy")
    with pytest.raises(terminal.TerminalUnavailable, match="Worker quarantined"):
        terminal._run_terminal_session(b"", threading.Event())
    assert not supervisor.created


def test_create_failure_reconciles_and_quarantines(supervisor, monkeypatch):
    def fail(plan):
        supervisor.created.append(plan.name)
        raise subprocess.TimeoutExpired("dummy-create", 1)
    monkeypatch.setattr(terminal, "_create_terminal", fail)
    with pytest.raises(terminal.TerminalUnavailable):
        terminal._run_terminal_session(b"", threading.Event())
    assert supervisor.quarantined == [supervisor.plan.name]
    _assert_clean(supervisor)


def test_attach_failure_reconciles_and_quarantines(supervisor, monkeypatch):
    def fail(plan, slave):
        raise OSError("dummy attach failure")
    monkeypatch.setattr(terminal, "_attach_terminal", fail)
    with pytest.raises(terminal.TerminalUnavailable):
        terminal._run_terminal_session(b"", threading.Event())
    assert supervisor.quarantined == [supervisor.plan.name]
    _assert_clean(supervisor)


def test_cleanup_failure_quarantines(supervisor, monkeypatch):
    supervisor.attach("pass")
    def fail(name):
        supervisor.removed.append(name)
        raise RuntimeError("dummy cleanup failure")
    monkeypatch.setattr(supervisor.main, "cleanup_job", fail)
    with pytest.raises(terminal.TerminalUnavailable, match="cleanup failed"):
        terminal._run_terminal_session(b"", threading.Event())
    assert supervisor.quarantined == [supervisor.plan.name]
    _assert_clean(supervisor)


def test_create_command_and_id_validation(monkeypatch):
    plan = terminal.TerminalPlan("rzxxy-job-dummy", (
        "docker", "run", "--runtime", "kata", "--rm", "--name", "rzxxy-job-dummy",
        "example.invalid/dummy@sha256:" + "0" * 64,
    ))
    captured = []
    def run(argv, **kwargs):
        captured.append((argv, kwargs))
        return SimpleNamespace(stdout=b"0" * 64 + b"\n")
    monkeypatch.setattr(subprocess, "run", run)
    terminal._create_terminal(plan)
    argv, kwargs = captured[0]
    assert argv[:4] == ("docker", "create", "--runtime", "kata")
    assert "--rm" not in argv
    assert kwargs["check"] and kwargs["timeout"] == terminal.CONTROL_TIMEOUT
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=b"unexpected"))
    with pytest.raises(terminal.TerminalUnavailable, match="identity"):
        terminal._create_terminal(plan)


def test_public_entry_still_locked(monkeypatch):
    monkeypatch.setattr(terminal, "_run_terminal_session", lambda *args: pytest.fail("public launch"))
    with pytest.raises(terminal.TerminalUnavailable, match="disabled"):
        terminal.open_terminal()


@pytest.mark.skipif(os.getenv("RZXXY_LIVE_KATA_TERMINAL") != "1",
                    reason="Requires dedicated Kata host and approved pinned test image")
def test_live_kata_terminal_opt_in():
    # Run only on a dedicated, drained validation host with approved image.
    assert os.getenv("RZXXY_RUNTIME") == "kata"
    result = terminal._run_terminal_session(
        b"printf '%s%s\\n' phase71- kata-ok\nexit\n", threading.Event()
    )
    assert result.reason == "exited" and result.exit_code == 0
    assert b"phase71-kata-ok" in result.output
    assert not terminal.is_quarantined()


def test_disconnect_after_create_releases_slot(supervisor, monkeypatch):
    disconnected = threading.Event()

    def create(plan):
        supervisor.created.append(plan.name)
        disconnected.set()

    monkeypatch.setattr(terminal, "_create_terminal", create)
    monkeypatch.setattr(terminal, "_attach_terminal", lambda *_: pytest.fail("attached"))
    result = terminal._run_terminal_session(b"", disconnected)
    assert result.reason == "disconnected"
    assert supervisor.removed == supervisor.created == [supervisor.plan.name]
    assert not supervisor.quarantined
    assert supervisor.main.slots.acquire(False)
    supervisor.main.slots.release()


def test_create_timeout_blocks_retry_until_recovery(supervisor, monkeypatch):
    def timeout(plan):
        supervisor.created.append(plan.name)
        raise subprocess.TimeoutExpired("docker", terminal.CONTROL_TIMEOUT)

    monkeypatch.setattr(terminal, "_create_terminal", timeout)
    with pytest.raises(terminal.TerminalUnavailable, match="unavailable"):
        terminal._run_terminal_session(b"", threading.Event())
    assert supervisor.removed == supervisor.quarantined == [supervisor.plan.name]
    with pytest.raises(terminal.TerminalUnavailable, match="quarantined"):
        terminal._run_terminal_session(b"", threading.Event())
    assert supervisor.created == [supervisor.plan.name]
    assert supervisor.main.slots.acquire(False)
    supervisor.main.slots.release()
