"""SRT 파싱/직렬화 + 타임코드 불변 검증.

핵심 제약: GPT 교정(③)은 텍스트만 바꾸고 타임코드는 절대 수정하지 않는다.
이 모듈의 verify_timecodes_unchanged()가 그 안전장치다.
"""
import re
from dataclasses import dataclass


@dataclass
class Segment:
    start: float  # 초 단위
    end: float
    text: str


def format_timestamp(seconds: float) -> str:
    """초 -> SRT 타임코드 (HH:MM:SS,mmm)"""
    if seconds < 0:
        seconds = 0.0
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1_000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_timestamp(ts: str) -> float:
    """SRT 타임코드 -> 초"""
    m = re.fullmatch(r"(\d+):(\d{2}):(\d{2})[,.](\d{3})", ts.strip())
    if not m:
        raise ValueError(f"잘못된 SRT 타임코드: {ts!r}")
    h, mi, s, ms = (int(g) for g in m.groups())
    return h * 3600 + mi * 60 + s + ms / 1000


def segments_to_srt(segments: list[Segment]) -> str:
    blocks = []
    for i, seg in enumerate(segments, start=1):
        blocks.append(
            f"{i}\n{format_timestamp(seg.start)} --> {format_timestamp(seg.end)}\n{seg.text.strip()}\n"
        )
    return "\n".join(blocks)


def parse_srt(text: str) -> list[Segment]:
    segments = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [l for l in block.splitlines() if l.strip()]
        if len(lines) < 2:
            continue
        # lines[0]=번호, lines[1]=타임코드, 나머지=텍스트
        m = re.match(r"(\S+)\s*-->\s*(\S+)", lines[1])
        if not m:
            raise ValueError(f"잘못된 SRT 블록: {block!r}")
        segments.append(Segment(
            start=parse_timestamp(m.group(1)),
            end=parse_timestamp(m.group(2)),
            text="\n".join(lines[2:]).strip(),
        ))
    return segments


def verify_timecodes_unchanged(original: list[Segment], corrected: list[Segment]) -> None:
    """세그먼트 수와 모든 타임코드가 동일한지 검증. 다르면 예외."""
    if len(original) != len(corrected):
        raise ValueError(
            f"세그먼트 수가 다릅니다: 원본 {len(original)}개 vs 교정 {len(corrected)}개"
        )
    for i, (o, c) in enumerate(zip(original, corrected), start=1):
        # 직렬화된 타임코드(밀리초 단위) 기준으로 비교
        if format_timestamp(o.start) != format_timestamp(c.start) or \
           format_timestamp(o.end) != format_timestamp(c.end):
            raise ValueError(f"세그먼트 #{i}의 타임코드가 변경되었습니다.")
