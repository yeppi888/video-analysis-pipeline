"""파이프라인 오케스트레이션 (①~⑥ 전 단계).

잡 상태는 outputs/<job_id>/status.json 에 기록되어 서버 재시작에도 유지된다.
"""
import json
import traceback
from datetime import datetime
from pathlib import Path

from app.edit import cut_video
from app.steps.step1_audio import extract_audio
from app.steps.step2_whisper import transcribe
from app.steps.step3_correct import correct
from app.steps.step4_scenes import detect_scenes, extract_keyframes
from app.steps.step5_analyze import analyze_scenes
from app.steps.step6_merge import merge

STEPS = [
    {"num": 1, "name": "오디오 추출", "implemented": True},
    {"num": 2, "name": "Whisper 자막 생성", "implemented": True},
    {"num": 3, "name": "GPT 자막 교정", "implemented": True},
    {"num": 4, "name": "장면 감지", "implemented": True},
    {"num": 5, "name": "장면별 GPT 분석", "implemented": True},
    {"num": 6, "name": "메타데이터 통합", "implemented": True},
]

# 결과 패널에 노출할 산출물: 파일명 -> 표시 라벨
OUTPUT_LABELS = {
    "audio.mp3": "① 추출된 오디오 (MP3)",
    "original.srt": "② 원본 자막 (SRT)",
    "corrected.srt": "③ 교정 자막 (SRT)",
    "metadata.json": "⑥ 장면 메타데이터 (JSON)",
    "edited.mp4": "✂ 컷 편집본 (MP4)",
}


def _write_status(job_dir: Path, status: dict) -> None:
    status["updated_at"] = datetime.now().isoformat(timespec="seconds")
    tmp = job_dir / "status.json.tmp"
    tmp.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(job_dir / "status.json")


def _collect_outputs(job_dir: Path) -> list[dict]:
    outputs = []
    for filename, label in OUTPUT_LABELS.items():
        if (job_dir / filename).exists():
            outputs.append({"file": filename, "label": label})
    return outputs


def init_status(job_id: str, job_dir: Path, filename: str, language: str = "ko") -> dict:
    status = {
        "job_id": job_id,
        "filename": filename,
        "language": language,  # GPT 프롬프트/분석 결과 언어: ko | en
        "status": "awaiting",  # 업로드 후 사용자가 분석 구간을 정할 때까지 대기
        "trim_state": "none",  # none | running | done
        "error": None,
        "steps": [
            {
                "num": s["num"],
                "name": s["name"],
                "state": "pending" if s["implemented"] else "not_implemented",
            }
            for s in STEPS
        ],
        "outputs": [],
    }
    _write_status(job_dir, status)
    return status


def mark_started(job_dir: Path, trimming: bool) -> None:
    """POST /start 시점에 동기적으로 호출되어 중복 시작을 막는다."""
    status = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
    status["status"] = "running"
    status["trim_state"] = "running" if trimming else "none"
    _write_status(job_dir, status)


def run_job(job_id: str, job_dir: Path, ranges: list[tuple[float, float]] | None) -> None:
    """사전 컷 편집(선택) 후 파이프라인 실행"""
    status = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
    try:
        upload = next(job_dir.glob("upload.*"))
        if ranges:
            video_path = job_dir / "source.mp4"
            cut_video(upload, ranges, video_path)
            upload.unlink()
            status["trim_state"] = "done"
            _write_status(job_dir, status)
        else:
            video_path = upload.rename(job_dir / f"source{upload.suffix}")
    except Exception as e:
        traceback.print_exc()
        status["status"] = "failed"
        status["error"] = f"구간 컷 편집 실패: {e}"
        _write_status(job_dir, status)
        return

    run_pipeline(job_id, job_dir, video_path)


def run_pipeline(job_id: str, job_dir: Path, video_path: Path) -> None:
    status = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
    language = status.get("language", "ko")

    def set_step_state(num: int, state: str) -> None:
        status["steps"][num - 1]["state"] = state
        status["outputs"] = _collect_outputs(job_dir)
        _write_status(job_dir, status)

    def set_step_progress(num: int):
        def on_progress(current: int, total: int) -> None:
            status["steps"][num - 1]["progress"] = {"current": current, "total": total}
            _write_status(job_dir, status)
        return on_progress

    try:
        set_step_state(1, "running")
        audio_path = extract_audio(video_path, job_dir)
        set_step_state(1, "done")

        set_step_state(2, "running")
        segments = transcribe(audio_path, job_dir)
        set_step_state(2, "done")

        set_step_state(3, "running")
        corrected_segments = correct(segments, job_dir, on_progress=set_step_progress(3), language=language)
        set_step_state(3, "done")

        set_step_state(4, "running")
        scenes = detect_scenes(video_path)
        keyframes = extract_keyframes(video_path, scenes, job_dir, on_progress=set_step_progress(4))
        set_step_state(4, "done")

        set_step_state(5, "running")
        analyses = analyze_scenes(scenes, keyframes, corrected_segments, on_progress=set_step_progress(5), language=language)
        set_step_state(5, "done")

        set_step_state(6, "running")
        merge(
            video_path,
            status["filename"],
            corrected_segments,
            scenes,
            keyframes,
            analyses,
            job_dir,
            language=language,
        )
        set_step_state(6, "done")

        status["status"] = "done"
        status["outputs"] = _collect_outputs(job_dir)
        _write_status(job_dir, status)
    except Exception as e:
        traceback.print_exc()
        for step in status["steps"]:
            if step["state"] == "running":
                step["state"] = "failed"
        status["status"] = "failed"
        status["error"] = str(e)
        status["outputs"] = _collect_outputs(job_dir)
        _write_status(job_dir, status)
