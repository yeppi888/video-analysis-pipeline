"""④ 장면 감지 (PySceneDetect) + 장면별 키프레임 추출 (ffmpeg)"""
import json
import subprocess
from pathlib import Path

from scenedetect import ContentDetector, detect

from app.config import FFMPEG_BIN, FFPROBE_BIN, SCENE_THRESHOLD


def get_video_info(video_path: Path) -> dict:
    cmd = [
        FFPROBE_BIN, "-v", "error",
        "-print_format", "json",
        "-show_format", "-show_streams",
        str(video_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError("ffprobe 실행 실패: " + (result.stderr or "").strip()[-300:])
    data = json.loads(result.stdout)

    video_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    fps = 0.0
    if video_stream.get("avg_frame_rate") and video_stream["avg_frame_rate"] != "0/0":
        num, _, den = video_stream["avg_frame_rate"].partition("/")
        if den and float(den) != 0:
            fps = round(float(num) / float(den), 2)
    return {
        "duration_sec": round(float(data.get("format", {}).get("duration", 0)), 2),
        "resolution": f"{video_stream.get('width', '?')}x{video_stream.get('height', '?')}",
        "fps": fps,
    }


def detect_scenes(video_path: Path) -> list[tuple[float, float]]:
    scene_list = detect(str(video_path), ContentDetector(threshold=SCENE_THRESHOLD))
    scenes = [(s.get_seconds(), e.get_seconds()) for s, e in scene_list]
    if not scenes:
        # 장면 전환이 없으면 영상 전체를 1개 장면으로 처리
        duration = get_video_info(video_path)["duration_sec"]
        scenes = [(0.0, duration)]
    return scenes


def extract_keyframes(video_path: Path, scenes: list[tuple[float, float]], out_dir: Path, on_progress=None) -> list[Path]:
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(exist_ok=True)
    paths = []
    for i, (start, end) in enumerate(scenes, start=1):
        if on_progress:
            on_progress(i, len(scenes))
        mid = (start + end) / 2
        frame_path = frames_dir / f"scene_{i:03d}.jpg"
        cmd = [
            FFMPEG_BIN, "-y",
            "-ss", f"{mid:.3f}",
            "-i", str(video_path),
            "-frames:v", "1",
            "-vf", "scale='min(768,iw)':-2",  # 긴 변 768px 제한 (GPT 토큰 절약)
            "-q:v", "4",
            str(frame_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0 or not frame_path.exists():
            raise RuntimeError(f"장면 {i} 키프레임 추출 실패")
        paths.append(frame_path)
    return paths
