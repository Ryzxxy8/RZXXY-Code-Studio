from pathlib import PurePosixPath
from fastapi import HTTPException
from app.db import connect

def safe_path(value:str)->str:
    p=PurePosixPath(value)
    if p.is_absolute() or not value or any(x in ("",".","..") for x in p.parts) or "\\" in value:raise HTTPException(400,"Invalid project file path")
    if len(value)>240:raise HTTPException(400,"File path is too long")
    return p.as_posix()
def list_projects(uid:int):
    with connect() as db:rows=db.execute("SELECT id,name,description,created_at,updated_at FROM projects WHERE user_id=? ORDER BY updated_at DESC,id DESC",(uid,)).fetchall()
    return [dict(x) for x in rows]
def create_project(uid:int,name:str,description:str):
    with connect() as db:
        cur=db.execute("INSERT INTO projects(user_id,name,description) VALUES(?,?,?)",(uid,name.strip(),description.strip()));pid=cur.lastrowid
        db.execute("INSERT INTO project_files(project_id,path,content) VALUES(?,?,?)",(pid,"main.py","print('Hello from RZXXY Code Studio!')\n"))
        row=db.execute("SELECT id,name,description,created_at,updated_at FROM projects WHERE id=?",(pid,)).fetchone()
    return dict(row)
def owned_project(uid:int,pid:int):
    with connect() as db:row=db.execute("SELECT id,name,description FROM projects WHERE id=? AND user_id=?",(pid,uid)).fetchone()
    if row is None:raise HTTPException(404,"Project not found")
    return dict(row)
def delete_project(uid:int,pid:int):
    with connect() as db:
        cur=db.execute("DELETE FROM projects WHERE id=? AND user_id=?",(pid,uid))
        if cur.rowcount==0:raise HTTPException(404,"Project not found")
def list_files(uid:int,pid:int):
    owned_project(uid,pid)
    with connect() as db:rows=db.execute("SELECT path,updated_at FROM project_files WHERE project_id=? ORDER BY path",(pid,)).fetchall()
    return [dict(x) for x in rows]
def read_file(uid:int,pid:int,path:str):
    owned_project(uid,pid);path=safe_path(path)
    with connect() as db:row=db.execute("SELECT content FROM project_files WHERE project_id=? AND path=?",(pid,path)).fetchone()
    if row is None:raise HTTPException(404,"File not found")
    return row["content"]
def write_file(uid:int,pid:int,path:str,content:str):
    owned_project(uid,pid);path=safe_path(path)
    if len(content)>200000:raise HTTPException(413,"File too large")
    with connect() as db:
        db.execute("INSERT INTO project_files(project_id,path,content) VALUES(?,?,?) ON CONFLICT(project_id,path) DO UPDATE SET content=excluded.content,updated_at=CURRENT_TIMESTAMP",(pid,path,content))
        db.execute("UPDATE projects SET updated_at=CURRENT_TIMESTAMP WHERE id=?",(pid,))
    return {"saved":True,"path":path}
