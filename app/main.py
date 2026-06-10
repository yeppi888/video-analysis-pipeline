"""FastAPI 앱: 업로드 / 상태 조회 / 산출물 다운로드 / 단일 페이지 서빙

실행: uvicorn app.main:app --reload
"""
import json
import re
import shutil
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.config import ALLOWED_VIDEO_EXTS, OUTPUTS_DIR, STATIC_DIR
from app.edit import mark_edit_running, normalize_ranges, read_edit_status, run_edit
from app.pipeline import OUTPUT_LABELS, init_status, mark_started, run_job

app = FastAPI(title="영상 자동 분석 파이프라인")

DOWNLOAD_MEDIA_TYPES = {
    ".mp3": "audio/mpeg",
    ".srt": "text/plain; charset=utf-8",
    ".json": "application/json",
    ".mp4": "video/mp4",
}

SOURCE_MEDIA_TYPES = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
    ".mkv": "video/x-matroska", ".avi": "video/x-msvideo",
    ".webm": "video/webm", ".wmv": "video/x-ms-wmv",
}


class EditRequest(BaseModel):
    ranges: list[list[float]]  # 남길 구간 [[시작초, 끝초], ...]


class StartRequest(BaseModel):
    ranges: list[list[float]] | None = None  # None이면 전체 영상 분석


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/jobs")
def create_job(file: UploadFile, background_tasks: BackgroundTasks, language: str = Form("ko")):
    if language not in ("ko", "en"):
        raise HTTPException(status_code=400, detail="language는 ko 또는 en만 가능합니다.")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"지원하지 않는 파일 형식입니다 ({ext or '확장자 없음'}). "
                   f"허용: {', '.join(sorted(ALLOWED_VIDEO_EXTS))}",
        )

    job_id = uuid.uuid4().hex[:12]
    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    # 사용자가 분석 구간을 정하기 전까지는 upload.* 로 보관
    video_path = job_dir / f"upload{ext}"
    with video_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    init_status(job_id, job_dir, file.filename or video_path.name, language=language)
    return {"job_id": job_id}


@app.post("/api/jobs/{job_id}/start")
def start_job(job_id: str, req: StartRequest, background_tasks: BackgroundTasks):
    """분석 시작. ranges가 있으면 해당 구간만 잘라낸 영상으로 파이프라인 실행"""
    job_dir = _job_dir_or_404(job_id)
    status = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
    if status["status"] != "awaiting":
        raise HTTPException(status_code=409, detail="이미 분석이 시작된 작업입니다.")

    ranges = None
    if req.ranges:
        try:
            ranges = normalize_ranges(req.ranges)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    mark_started(job_dir, trimming=bool(ranges))
    background_tasks.add_task(run_job, job_id, job_dir, ranges)
    return {"status": "running"}


def _job_dir_or_404(job_id: str) -> Path:
    # job_id는 uuid hex만 허용 (경로 탈출 방지)
    if not job_id.isalnum():
        raise HTTPException(status_code=400, detail="잘못된 job_id 입니다.")
    job_dir = OUTPUTS_DIR / job_id
    if not (job_dir / "status.json").exists():
        raise HTTPException(status_code=404, detail="작업을 찾을 수 없습니다.")
    return job_dir


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job_dir = _job_dir_or_404(job_id)
    return json.loads((job_dir / "status.json").read_text(encoding="utf-8"))


def _source_path_or_404(job_dir: Path) -> Path:
    # 분석 시작 전에는 upload.*, 시작 후에는 source.* 가 존재
    source = next(
        (p for pattern in ("source.*", "upload.*") for p in job_dir.glob(pattern)), None
    )
    if source is None:
        raise HTTPException(status_code=404, detail="원본 영상을 찾을 수 없습니다.")
    return source


@app.get("/api/jobs/{job_id}/source")
def get_source(job_id: str):
    """컷 편집 플레이어용 원본 영상 스트리밍"""
    source = _source_path_or_404(_job_dir_or_404(job_id))
    media_type = SOURCE_MEDIA_TYPES.get(source.suffix.lower(), "application/octet-stream")
    return FileResponse(source, media_type=media_type)


@app.post("/api/jobs/{job_id}/edit")
def start_edit(job_id: str, req: EditRequest, background_tasks: BackgroundTasks):
    job_dir = _job_dir_or_404(job_id)
    source = _source_path_or_404(job_dir)
    if read_edit_status(job_dir).get("status") == "running":
        raise HTTPException(status_code=409, detail="이미 편집이 진행 중입니다.")
    try:
        ranges = normalize_ranges(req.ranges)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    mark_edit_running(job_dir, ranges)
    background_tasks.add_task(run_edit, job_dir, source, ranges)
    return {"status": "running"}


@app.get("/api/jobs/{job_id}/edit")
def get_edit_status(job_id: str):
    return read_edit_status(_job_dir_or_404(job_id))


@app.get("/api/jobs/{job_id}/frames/{filename}")
def get_frame(job_id: str, filename: str):
    """장면 키프레임 썸네일 (결과 미리보기용)"""
    job_dir = _job_dir_or_404(job_id)
    if not re.fullmatch(r"scene_\d{3}\.jpg", filename):
        raise HTTPException(status_code=404, detail="허용되지 않은 파일입니다.")
    path = job_dir / "frames" / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="파일이 아직 생성되지 않았습니다.")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/api/jobs/{job_id}/files/{filename}")
def download_file(job_id: str, filename: str):
    job_dir = _job_dir_or_404(job_id)
    if filename not in OUTPUT_LABELS:
        raise HTTPException(status_code=404, detail="허용되지 않은 파일입니다.")
    path = job_dir / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="파일이 아직 생성되지 않았습니다.")
    media_type = DOWNLOAD_MEDIA_TYPES.get(path.suffix, "application/octet-stream")
    return FileResponse(path, media_type=media_type, filename=filename)
