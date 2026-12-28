import asyncio
from fastapi import FastAPI
from fastapi.responses import JSONResponse

app = FastAPI()
TIMEOUT_MS = 5
reserved = set()


@app.post("/reserve")
async def reserve(room: int):
    try:
        await asyncio.wait_for(asyncio.sleep(0.04), TIMEOUT_MS / 1000)
    except TimeoutError:
        return JSONResponse({"timeout_ms": TIMEOUT_MS}, 504)
    if room in reserved:
        return JSONResponse({"error": "already reserved"}, 409)
    reserved.add(room)
    return {"room": room}
