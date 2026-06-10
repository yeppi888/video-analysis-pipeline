"""⑥ 메타데이터 통합 → metadata.json"""
import json
from datetime import datetime
from pathlib import Path

from app.config import GPT_MODEL, WHISPER_MODEL
from app.srt_utils import Segment, format_timestamp
from app.steps.step4_scenes import get_video_info


def merge(
    video_path: Path,
    original_filename: str,
    segments: list[Segment],
    scenes: list[tuple[float, float]],
    keyframes: list[Path],
    analyses: list[dict],
    out_dir: Path,
    language: str = "ko",
) -> Path:
    info = get_video_info(video_path)

    metadata = {
        "video": {
            "filename": original_filename,
            **info,
        },
        "pipeline": {
            "processed_at": datetime.now().isoformat(timespec="seconds"),
            "whisper_model": WHISPER_MODEL,
            "gpt_model": GPT_MODEL,
            "output_language": language,
        },
        "subtitles": {
            "original_srt": "original.srt",
            "corrected_srt": "corrected.srt",
            "segment_count": len(segments),
        },
        "scenes": [
            {
                "index": a["index"],
                "start": format_timestamp(start).replace(",", "."),
                "end": format_timestamp(end).replace(",", "."),
                "start_sec": round(start, 3),
                "end_sec": round(end, 3),
                "keyframe": f"frames/{kf.name}",
                "subtitle_indexes": a["subtitle_indexes"],
                "subtitle_text": a["subtitle_text"],
                "analysis": a["analysis"],
            }
            for (start, end), kf, a in zip(scenes, keyframes, analyses)
        ],
    }

    out_path = out_dir / "metadata.json"
    out_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path
