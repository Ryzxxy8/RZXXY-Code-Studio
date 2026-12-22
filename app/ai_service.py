import httpx
from fastapi import HTTPException
from app.config import settings

async def chat(message:str,history:list[dict]):
    if not settings.ai_api_key or not settings.ai_model:
        raise HTTPException(503,"AI is not configured. Set RZXXY_AI_API_KEY and RZXXY_AI_MODEL on the server.")
    messages=[{"role":"system","content":"You are RZXXY Code Studio's coding assistant. Help explain, debug, and improve code. Never claim to execute code."}]
    for item in history[-12:]:
        if item.get("role") in ("user","assistant") and isinstance(item.get("content"),str):
            messages.append({"role":item["role"],"content":item["content"][:6000]})
    messages.append({"role":"user","content":message[:6000]})
    try:
        async with httpx.AsyncClient(timeout=45,follow_redirects=False) as client:
            response=await client.post(settings.ai_base_url.rstrip("/")+"/chat/completions",headers={"Authorization":"Bearer "+settings.ai_api_key},json={"model":settings.ai_model,"messages":messages,"max_completion_tokens":2048})
            response.raise_for_status()
            reply=response.json()["choices"][0]["message"]["content"]
            if not isinstance(reply,str): raise ValueError("Invalid reply")
            return {"reply":reply}
    except httpx.HTTPStatusError as exc:raise HTTPException(502,"AI provider rejected the request") from exc
    except (httpx.HTTPError,KeyError,IndexError,ValueError) as exc:raise HTTPException(502,"AI provider unavailable") from exc
