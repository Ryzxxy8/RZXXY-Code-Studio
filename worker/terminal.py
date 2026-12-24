"""Internal bounded terminal runtime; public terminal entry remains locked."""
import errno
import os
import pty
import re
import select
import subprocess
import time
import tty
import uuid
from threading import Event
from dataclasses import dataclass

from worker.quarantine import is_quarantined
from worker.runtime import RuntimeUnavailable, runtime_args

_PINNED_IMAGE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]*@sha256:[0-9a-f]{64}")


class TerminalUnavailable(RuntimeError):
    """The requested terminal cannot be safely provided."""


@dataclass(frozen=True)
class TerminalPlan:
    name: str
    argv: tuple[str, ...]


def prepare_terminal() -> TerminalPlan:
    """Build an internal launch plan only; never start or attach to a container.

    All configuration is server-owned. The internal supervisor below consumes
    this plan; no route or public admission path calls it.
    """
    if is_quarantined():
        raise TerminalUnavailable("Worker quarantined")
    image = os.environ.get("RZXXY_IMAGE_STANDARD", "")
    if not _PINNED_IMAGE.fullmatch(image):
        raise TerminalUnavailable("Pinned terminal image required")
    try:
        runtime = runtime_args()
    except RuntimeUnavailable:
        raise TerminalUnavailable("Isolation runtime unavailable") from None
    # Terminals must not fall back to ordinary Docker, even in development.
    if runtime != ["--runtime", "kata"] or is_quarantined():
        raise TerminalUnavailable("Terminal isolation unavailable")
    name = "rzxxy-job-" + uuid.uuid4().hex
    return TerminalPlan(name, (
        "docker", "run", *runtime, "--rm", "--name", name,
        "--label", "io.rzxxy.managed=execution", "--pull", "never",
        "--network", "none", "--ipc", "none", "--read-only",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--memory", "128m", "--memory-swap", "128m", "--cpus", "0.5",
        "--pids-limit", "32", "--ulimit", "nofile=64:64",
        "--ulimit", "core=0:0", "--user", "65534:65534",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16m",
        "--workdir", "/tmp", "--log-driver", "none",
        "--entrypoint", "/bin/sh", "-i", "-t", image,
    ))


def open_terminal() -> None:
    """Fail closed regardless of runtime or configuration until release approval."""
    raise TerminalUnavailable("Interactive terminal disabled")


# Server-owned limits; not accepted from clients.
MAX_INPUT_BYTES = 16 * 1024
MAX_OUTPUT_BYTES = 64 * 1024
WALL_SECONDS = 30.0
IDLE_SECONDS = 5.0
CONTROL_TIMEOUT = 5
POLL_SECONDS = 0.1
_CHUNK = 4096


@dataclass(frozen=True)
class TerminalResult:
    output: bytes
    reason: str
    exit_code: int | None


def _create_terminal(plan: TerminalPlan) -> None:
    # Separate create from start so cleanup can target an already-created
    # container. Do not use --rm: removal must be explicit and verified.
    argv = ("docker", "create", *(arg for arg in plan.argv[2:] if arg != "--rm"))
    result = subprocess.run(
        argv, capture_output=True, check=True, timeout=CONTROL_TIMEOUT
    )
    if not re.fullmatch(rb"[0-9a-f]{64}", result.stdout.strip()):
        raise TerminalUnavailable("Unexpected container identity")


def _attach_terminal(plan: TerminalPlan, slave: int):
    return subprocess.Popen(
        ("docker", "start", "-ai", plan.name),
        stdin=slave, stdout=slave, stderr=slave,
        close_fds=True, start_new_session=True,
    )


def _pump(proc, master: int, payload: bytes, disconnected: Event) -> TerminalResult:
    """Bounded nonblocking PTY exchange; no untrusted callbacks or queues."""
    output = bytearray()
    offset = 0
    started = last_activity = time.monotonic()
    while True:
        now = time.monotonic()
        if disconnected.is_set():
            return TerminalResult(bytes(output), "disconnected", None)
        if now - started >= WALL_SECONDS:
            return TerminalResult(bytes(output), "wall_timeout", None)
        if now - last_activity >= IDLE_SECONDS:
            return TerminalResult(bytes(output), "idle_timeout", None)
        wait = min(POLL_SECONDS, WALL_SECONDS - (now - started),
                   IDLE_SECONDS - (now - last_activity))
        readable, writable, _ = select.select(
            [master], [master] if offset < len(payload) else [], [], wait
        )
        if readable:
            try:
                chunk = os.read(master, min(_CHUNK, MAX_OUTPUT_BYTES - len(output) + 1))
            except BlockingIOError:
                chunk = None
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                chunk = b""  # Linux PTY EOF after the slave closes.
            if chunk == b"":
                return TerminalResult(bytes(output), "exited", proc.wait(timeout=CONTROL_TIMEOUT))
            if chunk:
                available = MAX_OUTPUT_BYTES - len(output)
                output.extend(chunk[:available])
                if len(chunk) > available:
                    return TerminalResult(bytes(output), "output_limit", None)
                last_activity = time.monotonic()
        if writable:
            try:
                sent = os.write(master, payload[offset:offset + _CHUNK])
            except BlockingIOError:
                sent = 0
            if sent:
                offset += sent
                last_activity = time.monotonic()
        if not readable and proc.poll() is not None:
            return TerminalResult(bytes(output), "exited", proc.returncode)


def _run_terminal_session(payload: bytes, disconnected: Event) -> TerminalResult:
    """Trusted internal bounded PTY exchange, not a remotely callable endpoint.

    The caller supplies finite input bytes and a disconnect event. No public
    ticket, WebSocket, shell route, or caller-provided command/image is accepted.
    A future authenticated streaming adapter must not bypass these limits.
    """
    if type(payload) is not bytes or len(payload) > MAX_INPUT_BYTES:
        raise TerminalUnavailable("Terminal input limit exceeded")
    if disconnected.is_set():
        return TerminalResult(b"", "disconnected", None)

    # Reuse the existing execution worker admission/cleanup state. Import lazily
    # so policy-only imports do not initialize the web worker.
    from worker.main import admission, slots, cleanup_job, isolate_failure

    with admission:
        if is_quarantined():
            raise TerminalUnavailable("Worker quarantined")
        if not slots.acquire(False):
            raise TerminalUnavailable("Worker busy")
    plan = None
    proc = None
    master = slave = None
    attempted_create = False
    uncertain = False
    cleanup_failed = False
    try:
        plan = prepare_terminal()
        if disconnected.is_set():
            return TerminalResult(b"", "disconnected", None)
        master, slave = pty.openpty()
        tty.setraw(slave)
        os.set_blocking(master, False)
        # Recheck quarantine under the admission lock immediately before create.
        # The slot remains reserved until cleanup finishes.
        with admission:
            if is_quarantined():
                raise TerminalUnavailable("Worker quarantined")
        attempted_create = True
        try:
            _create_terminal(plan)
            if disconnected.is_set():
                return TerminalResult(b"", "disconnected", None)
            with admission:
                if is_quarantined():
                    raise TerminalUnavailable("Worker quarantined")
                proc = _attach_terminal(plan, slave)
            os.close(slave)
            slave = None
            return _pump(proc, master, payload, disconnected)
        except BaseException:
            # A create/attach/wait error may leave an in-flight daemon operation.
            # Quarantine even if a subsequent removal appears successful.
            uncertain = True
            raise
    except (OSError, subprocess.SubprocessError, RuntimeError):
        raise TerminalUnavailable("Terminal session unavailable") from None
    finally:
        try:
            if proc is not None:
                try:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait(timeout=CONTROL_TIMEOUT)
                except (OSError, subprocess.SubprocessError, RuntimeError):
                    cleanup_failed = True
            for fd in (slave, master):
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        cleanup_failed = True
            if attempted_create:
                try:
                    cleanup_job(plan.name)
                except (OSError, subprocess.SubprocessError, RuntimeError):
                    cleanup_failed = True
            if uncertain or cleanup_failed:
                isolate_failure(plan.name)
        finally:
            slots.release()
        if cleanup_failed:
            raise TerminalUnavailable("Terminal cleanup failed") from None
