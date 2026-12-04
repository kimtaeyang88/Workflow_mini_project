from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from shared.database import db_manager
from shared.logger import get_logger
from voicemail.graph import build_graph
from voicemail.nodes import AUDIO_MIME_TYPES

logger = get_logger(__name__)

BASE_DIR = Path(__file__).resolve().parent   # src/
PROJECT_DIR = BASE_DIR.parent                # 프로젝트 루트
SAMPLES_DIR = PROJECT_DIR / "samples"

templates = Jinja2Templates(directory=BASE_DIR / "templates")


# 앱 시작/종료 시 DB 풀과 체크포인트 테이블을 관리합니다.
@asynccontextmanager
async def lifespan(app: FastAPI):
    await db_manager.initialize()  # 풀 오픈 + checkpointer.setup()
    yield
    await db_manager.close()


app = FastAPI(title="음성 비즈니스 메일 자동화 에이전트", lifespan=lifespan)


class ProcessRequest(BaseModel):
    audio_path: str = Field(description="음성 파일 경로 (예: samples/test_memo.wav)")
    thread_id: str = Field(description="실행 이력을 구분하는 스레드 ID")


def make_config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


@asynccontextmanager
async def get_graph():
    """풀에서 커넥션을 하나 빌려 checkpointer를 붙인 그래프를 만듭니다."""
    async with db_manager.pool.connection() as conn:
        checkpointer = db_manager.get_checkpointer(conn)
        yield build_graph().compile(checkpointer=checkpointer)


# 화면
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    samples = sorted(
        p.relative_to(PROJECT_DIR).as_posix()
        for p in SAMPLES_DIR.iterdir()
        if p.suffix.lower() in AUDIO_MIME_TYPES
    )
    return templates.TemplateResponse(request, "index.html", {"samples": samples})


# 워크플로우 실행
@app.post("/v1/voice-mail/process")
async def process_voice_mail(req: ProcessRequest):
    audio_path = Path(req.audio_path)
    if not audio_path.is_absolute():
        audio_path = PROJECT_DIR / audio_path  # 상대 경로는 프로젝트 루트 기준
    if not audio_path.is_file():
        raise HTTPException(status_code=404, detail=f"음성 파일을 찾을 수 없습니다: {req.audio_path}")

    logger.info("[API] 처리 시작 thread_id=%s, audio=%s", req.thread_id, audio_path)

    initial_state = {
        "audio_path": str(audio_path),
        "iteration_count": 0,  # 같은 thread_id로 다시 실행해도 보완 횟수를 0부터 시작
    }

    try:
        async with get_graph() as graph:
            result = await graph.ainvoke(initial_state, config=make_config(req.thread_id))
    except ValueError as e:  # 지원하지 않는 오디오 형식 등
        raise HTTPException(status_code=400, detail=str(e))

    logger.info("[API] 처리 완료 thread_id=%s, %s", req.thread_id, result.get("send_status"))
    return {"thread_id": req.thread_id, "result": result}


# 실행 이력 조회
@app.get("/v1/voice-mail/{thread_id}/history")
async def get_history(thread_id: str):
    config = make_config(thread_id)

    async with get_graph() as graph:
        final = await graph.aget_state(config)
        if not final.values:
            raise HTTPException(status_code=404, detail=f"thread_id '{thread_id}'의 이력이 없습니다.")

        history = []
        async for snapshot in graph.aget_state_history(config):
            history.append({
                "step": snapshot.metadata.get("step"),
                "next": list(snapshot.next),
                "created_at": snapshot.created_at,
                "quality_score": snapshot.values.get("quality_score"),
                "iteration_count": snapshot.values.get("iteration_count"),
                "subject": snapshot.values.get("subject"),
            })

    history.reverse()  # 최신순 -> 시간순
    return {"thread_id": thread_id, "final_state": final.values, "history": history}