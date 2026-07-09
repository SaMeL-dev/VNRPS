import logging
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

# .env 로드: 리포 루트 우선 (.env.example이 루트에 위치, 사용자가 루트에서 복사).
# backend/.env는 하위 호환용 fallback (기존 실행 스타일). __file__ 절대 경로 기준이라
# cwd가 backend/든 리포 루트든 안전. load_dotenv는 이미 설정된 os.environ을 덮지 않으므로
# 루트를 먼저 로드하면 루트 값이 우선된다.
# backend/vnrps/main.py → parent x3 = 리포 루트, parent x2 = backend/
_MAIN_PATH = Path(__file__).resolve()
for _env_candidate in (
    _MAIN_PATH.parent.parent.parent / ".env",  # 리포 루트
    _MAIN_PATH.parent.parent / ".env",          # backend/ (legacy)
):
    if _env_candidate.exists():
        load_dotenv(_env_candidate)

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
