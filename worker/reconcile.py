"""Offline cleanup for a dedicated, drained worker host."""
import argparse
import re
import subprocess

def reconcile(*, drained=False):
    if not drained:
        raise ValueError("Stop and drain worker before reconciliation")
    result=subprocess.run(["docker","ps","-aq","--filter","label=io.rzxxy.managed=execution"],capture_output=True,text=True,check=True,timeout=10)
    ids=result.stdout.split()
    for container in ids:
        if not re.fullmatch(r"[0-9a-f]{12,64}",container):
            raise ValueError("Unexpected container ID")
    for container in ids:
        subprocess.run(["docker","rm","-f",container],check=True,timeout=10)
    return len(ids)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--drained",action="store_true",required=True)
    print(reconcile(drained=parser.parse_args().drained))
