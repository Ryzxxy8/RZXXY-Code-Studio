import os,hmac,threading,subprocess,uuid,json,re
from fastapi import FastAPI,Header,HTTPException,Response
from pydantic import BaseModel,Field
from worker.runtime import runtime_args, RuntimeUnavailable
from worker.metrics import record, render
from worker.quarantine import is_quarantined, quarantine
import logging
log=logging.getLogger("rzxxy.worker")
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
slots=threading.BoundedSemaphore(2)
admission=threading.Lock()

def isolate_failure(name):
    with admission:
        quarantine()
    record("cleanup_failed")
    log.error("cleanup_failed job=%s",name)

def cleanup_job(name):
    """Confirm container absence; any uncertainty quarantines the worker."""
    result=subprocess.run(["docker","rm","-f",name],capture_output=True,timeout=5)
    if result.returncode and b"No such container" not in result.stderr:
        raise RuntimeError("Container removal failed")
    remaining=subprocess.run(["docker","ps","-aq","--filter","name=^/"+name+"$"],capture_output=True,check=True,timeout=5)
    if remaining.stdout.strip():
        raise RuntimeError("Container still present")

@app.get("/ready")
def ready():
    if is_quarantined():
        raise HTTPException(503,"Worker quarantined")
    try:
        runtime_args()
    except RuntimeUnavailable:
        raise HTTPException(503,"Isolation runtime unavailable")
    return {"ready":True}
class Job(BaseModel):
    code:str=Field(min_length=1,max_length=50000)
    stdin:str=Field(default="",max_length=8000)
    profile:str=Field(default="standard",pattern="^(standard|math)$")

@app.get("/metrics")
def metrics(authorization:str=Header(default="")):
    token=os.environ.get("RZXXY_METRICS_TOKEN","")
    if len(token)<32 or not hmac.compare_digest(authorization,"Bearer "+token):
        raise HTTPException(401,"Unauthorized")
    return Response(render(), media_type="text/plain; version=0.0.4")

@app.post("/run")
def run(job:Job,authorization:str=Header(default="")):
    token=os.environ.get("RZXXY_WORKER_TOKEN","")
    if len(token)<32 or not hmac.compare_digest(authorization,"Bearer "+token):
        record("unauthorized")
        raise HTTPException(401,"Unauthorized")
    if is_quarantined():
        raise HTTPException(503,"Worker quarantined")
    image=os.environ.get("RZXXY_IMAGE_"+job.profile.upper(),"")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]*@sha256:[0-9a-f]{64}", image):
        raise HTTPException(503,"Pinned image required")
    try:
        runtime=runtime_args()
    except RuntimeUnavailable:
        record("runtime_unavailable")
        log.warning("runtime_unavailable")
        raise HTTPException(503,"Isolation runtime unavailable")
    with admission:
        if is_quarantined():
            raise HTTPException(503,"Worker quarantined")
        if not slots.acquire(False):
            record("busy")
            raise HTTPException(429,"Worker busy")
        record("accepted")
    name="rzxxy-job-"+uuid.uuid4().hex
    proc=None
    buffers=[bytearray(),bytearray()]
    def drain(stream,buf):
        while True:
            chunk=stream.read(4096)
            if not chunk:break
            buf.extend(chunk[:max(0,12000-len(buf))])
    try:
        cmd=["docker","run",*runtime,"--rm","--name",name,"--label","io.rzxxy.managed=execution","--pull","never","--network","none","--ipc","none","--read-only","--cap-drop","ALL","--security-opt","no-new-privileges","--memory","128m","--memory-swap","128m","--cpus","0.5","--pids-limit","32","--ulimit","nofile=64:64","--ulimit","core=0:0","--user","65534:65534","--tmpfs","/tmp:rw,noexec,nosuid,nodev,size=16m","--log-driver","none","-i",image,"python","-I","-c","import sys,json,io; j=json.load(sys.stdin); sys.stdin=io.StringIO(j['stdin']); exec(compile(j['code'],'<user>','exec'),{'__name__':'__main__'})"]
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        readers=[threading.Thread(target=drain,args=(s,b),daemon=True) for s,b in zip((proc.stdout,proc.stderr),buffers)]
        for t in readers:t.start()
        def feed():
            try:
                with proc.stdin:proc.stdin.write(json.dumps(job.model_dump()).encode())
            except OSError:pass
        threading.Thread(target=feed,daemon=True).start()
        timed=False
        try:proc.wait(timeout=8)
        except subprocess.TimeoutExpired:timed=True
        finally:
            try:
                if proc.poll() is None:proc.kill()
                proc.wait(timeout=5)
            finally:
                try:
                    cleanup_job(name)
                except (OSError,subprocess.SubprocessError,RuntimeError):
                    isolate_failure(name)
                    raise HTTPException(503,"Worker cleanup failed")
        for t in readers:t.join(timeout=2)
        record("timeout" if timed else "completed")
        return {"stdout":buffers[0].decode(errors="replace"),"stderr":buffers[1].decode(errors="replace"),"exit_code":None if timed else proc.returncode,"timed_out":timed}
    except (OSError,subprocess.SubprocessError,RuntimeError):
        # A failed launch or wait may have left a Docker workload. Do not resume
        # until the locked restart wrapper verifies reconciliation.
        isolate_failure(name)
        record("execution_failed")
        log.error("execution_failed job=%s",name)
        raise HTTPException(503,"Worker execution failed")
    finally:slots.release()
