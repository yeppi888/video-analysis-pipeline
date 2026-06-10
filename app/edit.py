"""컷 편집: 선택된 시간 구간만 이어붙여 edited.mp4 생성 (ffmpeg trim+concat 재인코딩)"""
import json
import subprocess
import traceback
from datetime import datetime
from pathlib import Path

from app.config import FFMPEG_BIN

MERGE_EPSILON = 0.05  # 이 간격(초) 이하로 붙어 있는 구간은 하나로 병합


def normalize_ranges(ranges: list[list[float]]) -> list[tuple[float, float]]:
    """정렬 + 겹침/인접 구간 병합 + 유효성 검증"""
    cleaned = []
    for r in ranges:
        if len(r) != 2:
            raise ValueError("구간은 [시작, 끝] 두 값이어야 합니다.")
        start, end = max(0.0, float(r[0])), float(r[1])
        if end - start < 0.1:
            raise ValueError(f"구간이 너무 짧습니다: {start:.2f}~{end:.2f}초")
        cleaned.append((start, end))
    if not cleaned:
        raise ValueError("남길 구간을 1개 이상 선택하세요.")

    cleaned.sort()
    merged = [cleaned[0]]
    for start, end in cleaned[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end + MERGE_EPSILON:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def cut_video(video_path: Path, ranges: list[tuple[float, float]], out_path: Path) -> None:
    filters = []
    for i, (start, end) in enumerate(ranges):
        filters.append(f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS[v{i}]")
        filters.append(f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[a{i}]")
    pairs = "".join(f"[v{i}][a{i}]" for i in range(len(ranges)))
    filters.append(f"{pairs}concat=n={len(ranges)}:v=1:a=1[outv][outa]")

    cmd = [
        FFMPEG_BIN, "-y",
        "-i", str(video_path),
        "-filter_complex", ";".join(filters),
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "veryfast",
        "-c:a", "aac",
        "-movflags", "+faststart",
        str(out_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0 or not out_path.exists():
        tail = (result.stderr or "").strip().splitlines()[-5:]
        raise RuntimeError("ffmpeg 컷 편집 실패: " + " / ".join(tail))


def _write_edit_status(job_dir: Path, status: dict) -> None:
    status["updated_at"] = datetime.now().isoformat(timespec="seconds")
    tmp = job_dir / "edit_status.json.tmp"
    tmp.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(job_dir / "edit_status.json")


def read_edit_status(job_dir: Path) -> dict:
    path = job_dir / "edit_status.json"
    if not path.exists():
        return {"status": "none"}
    return json.loads(path.read_text(encoding="utf-8"))


def mark_edit_running(job_dir: Path, ranges: list[tuple[float, float]]) -> None:
    _write_edit_status(job_dir, {"status": "running", "error": None, "ranges": ranges})


def run_edit(job_dir: Path, video_path: Path, ranges: list[tuple[float, float]]) -> None:
    try:
        cut_video(video_path, ranges, job_dir / "edited.mp4")
        _write_edit_status(job_dir, {
            "status": "done",
            "error": None,
            "ranges": ranges,
            "output": "edited.mp4",
        })
    except Exception as e:
        traceback.print_exc()
        _write_edit_status(job_dir, {"status": "failed", "error": str(e), "ranges": ranges})
