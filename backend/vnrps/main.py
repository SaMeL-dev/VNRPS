from fastapi import FastAPI

from vnrps.api.scene import router as scene_router

app = FastAPI(title="VNRPS", version="0.1.0")
app.include_router(scene_router)


@app.get("/health")
async def health():
    return {"status": "ok"}
