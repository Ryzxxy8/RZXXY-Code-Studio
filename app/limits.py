import time
import hashlib
import redis
from fastapi import HTTPException
from app.config import settings

LUA = "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n"

from app.db import connect

def consume(key, limit, window=60):
    if settings.production or settings.redis_url:
        if not settings.redis_url:
            raise HTTPException(503,"Distributed quota unavailable")
        try:
            client=redis.Redis.from_url(settings.redis_url,socket_timeout=2,socket_connect_timeout=2)
            try:
                digest=hashlib.sha256(key.encode()).hexdigest()
                hits=client.eval(LUA,1,"rzxxy:quota:"+digest+":"+str(window),window)
                return int(hits)<=limit
            finally:
                client.close()
        except (redis.RedisError,ValueError):
            raise HTTPException(503,"Distributed quota unavailable")
    now=int(time.time())
    bucket=now//window
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS rate_limits(key TEXT PRIMARY KEY,bucket INTEGER NOT NULL,hits INTEGER NOT NULL)")
        db.execute("INSERT INTO rate_limits VALUES(?,?,1) ON CONFLICT(key) DO UPDATE SET hits=CASE WHEN bucket=excluded.bucket THEN hits+1 ELSE 1 END,bucket=excluded.bucket",(key,bucket))
        hits=db.execute("SELECT hits FROM rate_limits WHERE key=?",(key,)).fetchone()[0]
        return hits<=limit

def audit(event, status):
    with connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS security_audit(id INTEGER PRIMARY KEY,event TEXT NOT NULL,status INTEGER NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        db.execute("INSERT INTO security_audit(event,status) VALUES(?,?)",(event,status))
