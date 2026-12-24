"""Restart recovery for a dedicated single-worker Docker host."""
import fcntl
import os
from worker.reconcile import reconcile, LOCK_PATH
from worker.quarantine import clear_after_reconcile

def main():
    # All worker launches on this host must use this wrapper and lock path.
    with open(LOCK_PATH,"a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        reconcile(drained=True)
        clear_after_reconcile()
        os.set_inheritable(lock.fileno(),True)
        os.execvp("uvicorn",["uvicorn","worker.main:app","--host","127.0.0.1","--port","8001","--workers","1"])

if __name__=="__main__":
    main()
