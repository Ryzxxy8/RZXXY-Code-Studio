from pathlib import Path
from app.config import settings
class WorkspaceError(ValueError): pass

def resolve(relative: str) -> Path:
    root = settings.workspace_path
    path = (root / relative).resolve()
    if path != root and root not in path.parents:
        raise WorkspaceError('Path escapes workspace')
    return path

def list_files() -> list[str]:
    root = settings.workspace_path
    return sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and not any(x.startswith('.') for x in p.relative_to(root).parts))[:1000]

def read_file(relative: str) -> str:
    p = resolve(relative)
    if not p.is_file(): raise FileNotFoundError(relative)
    if p.stat().st_size > 200000: raise WorkspaceError('File too large')
    return p.read_text(encoding='utf-8')

def write_file(relative: str, content: str) -> None:
    p = resolve(relative); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(content, encoding='utf-8')
