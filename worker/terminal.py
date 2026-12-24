"""Internal terminal sandbox policy. No launcher, public route or PTY is enabled."""
import os
import re
import uuid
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

    All configuration is server-owned. A future supervisor must implement
    admission, I/O limits, deadlines, cleanup and quarantine before launching.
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
