import subprocess, threading, uuid
from app.config import settings
class RunnerUnavailable(RuntimeError): pass
_slots=threading.BoundedSemaphore(2)

def run_python(code: str) -> dict:
    if settings.production or not settings.enable_docker_runner:
        raise RunnerUnavailable("Local runner disabled; production requires a separate sandbox service.")
    if not _slots.acquire(blocking=False):
        raise RunnerUnavailable("Runner busy")
    name="rzxxy-"+uuid.uuid4().hex
    proc=None
    output=[bytearray(),bytearray()]
    timed_out=False
    def drain(stream, target):
        while True:
            chunk=stream.read(4096)
            if not chunk: break
            target.extend(chunk)
            if len(target)>12000: del target[:-12000]
    try:
        cmd=["docker","run","--rm","--name",name,"--pull","never","--network","none","--read-only","--cap-drop","ALL","--security-opt","no-new-privileges","--memory","128m","--memory-swap","128m","--cpus","0.5","--pids-limit","32","--user","65534:65534","--tmpfs","/tmp:rw,noexec,nosuid,nodev,size=16m","--log-driver","none","-i","python:3.12-alpine","python","-I","-"]
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        readers=[threading.Thread(target=drain,args=(s,b),daemon=True) for s,b in zip((proc.stdout,proc.stderr),output)]
        for t in readers:t.start()
        def feed():
            try:
                with proc.stdin: proc.stdin.write(code.encode())
            except (BrokenPipeError,OSError): pass
        writer=threading.Thread(target=feed,daemon=True);writer.start()
        try: proc.wait(timeout=max(1,min(settings.run_timeout_seconds,30)))
        except subprocess.TimeoutExpired: timed_out=True
        finally:
            if proc.poll() is None: proc.kill()
            proc.wait(timeout=5)
            subprocess.run(["docker","rm","-f",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
        for t in readers:t.join(timeout=2)
        return {"stdout":output[0].decode(errors="replace"),"stderr":"Execution timed out" if timed_out else output[1].decode(errors="replace"),"exit_code":None if timed_out else proc.returncode,"timed_out":timed_out}
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise RunnerUnavailable("Docker runner unavailable or cleanup failed") from exc
    finally:
        _slots.release()
