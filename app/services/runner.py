import subprocess, tempfile
from pathlib import Path
from app.config import settings
class RunnerUnavailable(RuntimeError): pass

def run_python(code: str) -> dict:
    if not settings.enable_docker_runner:
        raise RunnerUnavailable('Runner disabled. Configure Docker and explicitly enable it.')
    with tempfile.TemporaryDirectory(prefix='rzxxy-') as tmp:
        Path(tmp, 'main.py').write_text(code, encoding='utf-8')
        cmd = ['docker','run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','128m','--cpus','0.5','--pids-limit','64','--user','65534:65534','--tmpfs','/tmp:rw,noexec,nosuid,size=16m','-v',f'{tmp}:/code:ro','-w','/code','python:3.12-alpine','python','-I','/code/main.py']
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=settings.run_timeout_seconds)
            return {'stdout':r.stdout[-12000:],'stderr':r.stderr[-12000:],'exit_code':r.returncode,'timed_out':False}
        except subprocess.TimeoutExpired:
            return {'stdout':'','stderr':'Execution timed out','exit_code':None,'timed_out':True}
        except FileNotFoundError as e:
            raise RunnerUnavailable('Docker executable not found') from e
