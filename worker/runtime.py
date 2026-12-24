"""Administrator-selected runtime; no fallback from Kata to runc."""
import os
import subprocess
import json

class RuntimeUnavailable(Exception):
    pass

def runtime_args():
    mode=os.getenv("RZXXY_RUNTIME","docker")
    production=os.getenv("RZXXY_PRODUCTION","false").lower() in ("1","true","yes")
    if mode=="docker" and not production:
        return []
    if mode!="kata":
        raise RuntimeUnavailable()
    try:
        result=subprocess.run(["docker","info","--format","{{json .Runtimes}}"],capture_output=True,text=True,check=True,timeout=5)
        if "kata" not in json.loads(result.stdout):
            raise RuntimeUnavailable()
    except (OSError,subprocess.SubprocessError,ValueError,TypeError):
        raise RuntimeUnavailable() from None
    return ["--runtime","kata"]
