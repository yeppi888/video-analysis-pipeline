"""⑤ 장면별 GPT 분석: 키프레임 이미지 + 해당 구간 교정 자막 → 구조화된 분석 JSON"""
import base64
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from app.config import GPT_MODEL, MAX_CONCURRENCY
from app.openai_client import get_client
from app.srt_utils import Segment

SYSTEM_PROMPTS = {
    "ko": (
        "너는 영상 장면 분석 전문가다. 장면의 키프레임 이미지와 해당 구간의 자막을 보고 분석하라.\n"
        "반드시 아래 키를 가진 JSON으로만 응답하라 (모든 값은 한국어):\n"
        "{\n"
        '  "summary": "장면 핵심 내용 1~2문장 요약",\n'
        '  "visual_description": "화면에 보이는 것 묘사",\n'
        '  "objects": ["화면 속 주요 사물/인물"],\n'
        '  "mood": "장면의 분위기",\n'
        '  "keywords": ["검색용 키워드 3~7개"]\n'
        "}"
    ),
    "en": (
        "You are an expert video scene analyst. Analyze the scene using its keyframe image "
        "and the subtitles from that time range.\n"
        "Respond ONLY with JSON using these keys (all values in English):\n"
        "{\n"
        '  "summary": "1-2 sentence summary of the scene",\n'
        '  "visual_description": "description of what is visible on screen",\n'
        '  "objects": ["main objects/people in the frame"],\n'
        '  "mood": "mood of the scene",\n'
        '  "keywords": ["3-7 search keywords"]\n'
        "}"
    ),
}

USER_TEXTS = {
    "ko": "장면 구간: {start:.1f}초 ~ {end:.1f}초\n이 구간의 자막:\n{subs}",
    "en": "Scene range: {start:.1f}s ~ {end:.1f}s\nSubtitles in this range:\n{subs}",
}

NO_SUBTITLE = {"ko": "(자막 없음)", "en": "(no subtitles)"}

ANALYSIS_KEYS = ["summary", "visual_description", "objects", "mood", "keywords"]


def _analyze_one(client, keyframe: Path, subtitle_text: str, start: float, end: float, language: str) -> dict:
    lang = language if language in SYSTEM_PROMPTS else "ko"
    b64 = base64.b64encode(keyframe.read_bytes()).decode()
    user_text = USER_TEXTS[lang].format(
        start=start, end=end,
        subs=subtitle_text if subtitle_text.strip() else NO_SUBTITLE[lang],
    )
    resp = client.chat.completions.create(
        model=GPT_MODEL,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPTS[lang]},
            {"role": "user", "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]},
        ],
    )
    data = json.loads(resp.choices[0].message.content)
    return {k: data.get(k) for k in ANALYSIS_KEYS}


def subtitles_in_range(segments: list[Segment], start: float, end: float) -> list[int]:
    """장면 구간과 겹치는 자막의 인덱스(1-based, SRT 번호와 동일) 목록"""
    return [
        i for i, s in enumerate(segments, start=1)
        if s.start < end and s.end > start
    ]


def analyze_scenes(
    scenes: list[tuple[float, float]],
    keyframes: list[Path],
    segments: list[Segment],
    on_progress=None,
    language: str = "ko",
) -> list[dict]:
    client = get_client()

    def task(args):
        i, (start, end), keyframe = args
        indexes = subtitles_in_range(segments, start, end)
        text = "\n".join(segments[j - 1].text for j in indexes)
        try:
            analysis = _analyze_one(client, keyframe, text, start, end, language)
        except Exception:
            try:  # 1회 재시도
                analysis = _analyze_one(client, keyframe, text, start, end, language)
            except Exception as e:
                analysis = {"error": f"분석 실패: {e}"}
        return {
            "index": i,
            "subtitle_indexes": indexes,
            "subtitle_text": text,
            "analysis": analysis,
        }

    jobs = list(zip(range(1, len(scenes) + 1), scenes, keyframes))
    results_by_index: dict[int, dict] = {}
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        futures = [pool.submit(task, j) for j in jobs]
        for n, fut in enumerate(as_completed(futures), start=1):
            r = fut.result()
            results_by_index[r["index"]] = r
            if on_progress:
                on_progress(n, len(jobs))
    return [results_by_index[i] for i in range(1, len(jobs) + 1)]
