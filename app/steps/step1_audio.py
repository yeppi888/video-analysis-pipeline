"""① 오디오 추출: 영상에서 모노 16kHz 64kbps MP3 추출 (Whisper API 25MB 제한 대응)"""
import subprocess
from pathlib import Path

from app.config import FFMPEG_BIN

WHISPER_UPLOAD_LIMIT_MB = 25


def extract_audio(video_path: Path, out_dir: Path) -> Path:
    audio_path = out_dir / "audio.mp3"
    cmd = [
        FFMPEG_BIN, "-y",
        "-i", str(video_path),
        "-vn",            # 영상 스트림 제거
        "-ac", "1",       # 모노
        "-ar", "16000",   # 16kHz
        "-b:a", "64k",    # 64kbps
        str(audio_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        tail = (result.stderr or "").strip().splitlines()[-5:]
        raise RuntimeError("ffmpeg 오디오 추출 실패: " + " / ".join(tail))
    if not audio_path.exists() or audio_path.stat().st_size == 0:
        raise RuntimeError("오디오 파일이 생성되지 않았습니다. 영상에 오디오 트랙이 있는지 확인하세요.")

    size_mb = audio_path.stat().st_size / (1024 * 1024)
    if size_mb > WHISPER_UPLOAD_LIMIT_MB:
        raise RuntimeError(
            f"추출된 오디오가 {size_mb:.1f}MB로 Whisper API 제한({WHISPER_UPLOAD_LIMIT_MB}MB)을 초과합니다. "
            "더 짧은 영상을 사용해 주세요."
        )
    return audio_path
