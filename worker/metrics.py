"""Small, bounded process-local Prometheus registry; never records payloads."""
import threading
from collections import Counter

EVENTS = ("runtime_unavailable", "cleanup_failed", "execution_failed", "timeout", "busy", "accepted", "completed", "unauthorized")
_lock = threading.Lock()
_counts = Counter()

def record(event):
    if event not in EVENTS:
        raise ValueError("Unknown metric")
    with _lock:
        _counts[event] += 1

def render():
    with _lock:
        counts = dict(_counts)
    return "# HELP rzxxy_worker_events_total Worker event count.\n# TYPE rzxxy_worker_events_total counter\n" + "".join(
        f'rzxxy_worker_events_total{{event="{name}"}} {counts.get(name, 0)}\n'
        for name in EVENTS
    )
