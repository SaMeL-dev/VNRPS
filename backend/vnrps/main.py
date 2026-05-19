from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from vnrps.api.memory import router as memory_router  # noqa: E402
from vnrps.api.scene import router as scene_router  # noqa: E402

app = FastAPI(title="VNRPS", version="0.1.0")
app.include_router(scene_router)
app.include_router(memory_router)


@app.get("/health")
async def health():
    return {"status": "ok"}
