"""Durable marker on the dedicated host and process-local fail-closed state."""
import threading
from pathlib import Path

MARKER = Path("/run/rzxxy-worker.quarantine")
_lock = threading.Lock()
_failed = False

def is_quarantined():
    with _lock:
        if _failed:
            return True
        try:
            MARKER.stat()
        except FileNotFoundError:
            return False
        except OSError:
            return True
        return True

def quarantine():
    global _failed
    with _lock:
        _failed = True
        try:
            MARKER.touch(mode=0o600, exist_ok=True)
        except OSError:
            # This process remains closed. Production restart wrapper must reconcile.
            return False
        return True

def clear_after_reconcile():
    """Called only by the locked startup wrapper after verified reconciliation."""
    MARKER.unlink(missing_ok=True)
