"""② Whisper API 자막 생성 → original.srt"""
from pathlib import Path

from app.config import WHISPER_MODEL
from app.openai_client import get_client
from app.srt_utils import Segment, segments_to_srt


def transcribe(audio_path: Path, out_dir: Path) -> list[Segment]:
    client = get_client()
    with audio_path.open("rb") as f:
        resp = client.audio.transcriptions.create(
            model=WHISPER_MODEL,
            file=f,
            response_format="verbose_json",
        )

    segments = [
        Segment(start=float(s.start), end=float(s.end), text=s.text.strip())
        for s in (resp.segments or [])
        if s.text and s.text.strip()
    ]
    if not segments:
        raise RuntimeError("Whisper가 자막을 생성하지 못했습니다. 영상에 음성이 있는지 확인하세요.")

    (out_dir / "original.srt").write_text(segments_to_srt(segments), encoding="utf-8")
    return segments
