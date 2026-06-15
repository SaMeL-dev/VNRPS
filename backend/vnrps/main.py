import logging
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# vnrps.* 로거를 stdout에 출력. uvicorn은 자기 logger(uvicorn.access/error)에만
# 핸들러를 붙이고 root에는 안 붙이므로, vnrps.* INFO/WARNING이 통째로 폐기되어
# QA 진단 가시성이 0이었다 (QA 5라운드 4차 후속, traceback·회복 시도 로그 누락 근원).
# 명시 핸들러 부착 + propagate=False로 uvicorn root 핸들러와 충돌 회피.
_vnrps_logger = logging.getLogger("vnrps")
if not _vnrps_logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    )
    _vnrps_logger.addHandler(_handler)
_vnrps_logger.setLevel(logging.INFO)
_vnrps_logger.propagate = False

from vnrps.api.llm import router as llm_router  # noqa: E402
from vnrps.api.memory import router as memory_router  # noqa: E402
from vnrps.api.scene import router as scene_router  # noqa: E402
from vnrps.api.session import router as session_router  # noqa: E402
from vnrps.api.settings import router as settings_router  # noqa: E402
from vnrps.api.stories import router as stories_router  # noqa: E402
from vnrps.api.turn import router as turn_router  # noqa: E402

app = FastAPI(title="VNRPS", version="0.2.0")
app.include_router(scene_router)
app.include_router(memory_router)
app.include_router(turn_router)
app.include_router(settings_router)
app.include_router(llm_router)
app.include_router(session_router)
app.include_router(stories_router)


@app.get("/health")
async def health():
    return {"status": "ok"}
