"""Offline cleanup for a dedicated, drained worker host."""
import argparse
import re
import subprocess
import fcntl

LOCK_PATH = "/run/rzxxy-worker.lock"
LABEL = "label=io.rzxxy.managed=execution"

def managed_ids():
    result=subprocess.run(["docker","ps","-aq","--no-trunc","--filter",LABEL],capture_output=True,text=True,check=True,timeout=10)
    ids=result.stdout.split()
    if any(not re.fullmatch(r"[0-9a-f]{64}", container) for container in ids):
        raise ValueError("Unexpected container ID")
    return ids

def reconcile(*, drained=False, expected_id=None):
    if not drained:
        raise ValueError("Stop and drain worker before reconciliation")
    ids=managed_ids()
    if expected_id is not None and (not re.fullmatch(r"[0-9a-f]{64}", expected_id) or ids != [expected_id]):
        raise ValueError("Managed containers differ from the exact expected orphan")
    for container in ids:
        subprocess.run(["docker","rm","-f",container],check=True,timeout=10)
    if managed_ids():
        raise RuntimeError("Managed containers remain after reconciliation")
    return len(ids)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--drained",action="store_true",required=True)
    args=parser.parse_args()
    with open(LOCK_PATH,"a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        print(reconcile(drained=args.drained))
