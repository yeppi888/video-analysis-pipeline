"""잡 산출물 요약 출력: python scripts/inspect_job.py outputs/<job_id>"""
import io
import json
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

job = Path(sys.argv[1])

print("--- original.srt (앞부분) ---")
print(job.joinpath("original.srt").read_text(encoding="utf-8")[:400])
print("--- corrected.srt (앞부분) ---")
print(job.joinpath("corrected.srt").read_text(encoding="utf-8")[:400])

meta = json.loads(job.joinpath("metadata.json").read_text(encoding="utf-8"))
print("--- metadata.json ---")
print("video:", meta["video"])
print("pipeline:", meta["pipeline"])
print("subtitles:", meta["subtitles"])
print("scene count:", len(meta["scenes"]))
for sc in meta["scenes"]:
    a = sc["analysis"]
    summary = a.get("summary") or a.get("error")
    print(f"  #{sc['index']} {sc['start']}~{sc['end']} | 자막 {len(sc['subtitle_indexes'])}개")
    print(f"     요약: {summary}")
    print(f"     키워드: {a.get('keywords')}")
