"""original.srt와 corrected.srt의 타임코드가 완전히 동일한지 전수 검증하는 스크립트.

사용법: python scripts/check_timecodes.py outputs/<job_id>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.srt_utils import parse_srt, verify_timecodes_unchanged


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    job_dir = Path(sys.argv[1])
    original = parse_srt((job_dir / "original.srt").read_text(encoding="utf-8"))
    corrected = parse_srt((job_dir / "corrected.srt").read_text(encoding="utf-8"))
    try:
        verify_timecodes_unchanged(original, corrected)
    except ValueError as e:
        print(f"실패: {e}")
        sys.exit(1)
    print(f"통과: 세그먼트 {len(original)}개, 모든 타임코드 동일")


if __name__ == "__main__":
    main()
