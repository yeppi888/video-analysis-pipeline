# 영상 자동 분석 파이프라인 — 구현 계획

> 승인 후 이 문서를 프로젝트 폴더에 `PLAN.md`로 복사하는 것이 구현 0단계입니다.

## Context

영상 파일 1개를 업로드하면 자동으로 ①오디오 추출 → ②Whisper 자막 생성 → ③GPT 자막 교정 → ④장면 감지 → ⑤장면별 GPT 분석 → ⑥메타데이터 통합까지 수행하고, **원본 SRT / 교정 SRT / 장면 메타데이터 JSON** 3개 파일을 내려받을 수 있는 웹 페이지를 만든다.

**핵심 제약**
- 자막 교정 시 **타임코드는 절대 수정 금지** — GPT는 텍스트만 교정하고, 타임코드는 원본을 그대로 재사용
- 모든 API 키는 `.env` 파일로 관리 (코드에 하드코딩 금지)

**확정된 기술 결정** (사용자 선택)
- 자막 생성: **OpenAI Whisper API** (`whisper-1`)
- 장면 분석: **키프레임 이미지 + 자막** 을 GPT 비전 모델에 입력
- 웹 스택: **FastAPI + 단일 HTML 페이지** (바닐라 JS)

## 기술 스택

| 구성 요소 | 선택 | 용도 |
|---|---|---|
| Python 3.11+ | 런타임 | |
| FastAPI + uvicorn | 웹 서버 | 업로드 API, 진행률 조회, 파일 다운로드 |
| ffmpeg / ffprobe | 외부 바이너리 | ①오디오 추출, ④키프레임 추출, 영상 정보 |
| OpenAI Python SDK | API 클라이언트 | ②Whisper, ③⑤GPT (`gpt-4o`, .env로 모델명 변경 가능) |
| PySceneDetect | 라이브러리 | ④장면 경계 감지 (ContentDetector) |
| python-dotenv | 설정 | `.env` 로딩 |

사전 조건: ffmpeg가 PATH에 있어야 함 (없으면 설치 안내 후 진행).

## 디렉터리 구조

```
PROJECT/
├─ PLAN.md                  # 이 계획 문서
├─ requirements.txt
├─ .env.example             # OPENAI_API_KEY=, GPT_MODEL=gpt-4o 등 (실제 .env는 gitignore)
├─ .gitignore
├─ app/
│  ├─ main.py               # FastAPI 앱: 업로드/상태/다운로드 API + 정적 파일 서빙
│  ├─ pipeline.py           # ①~⑥ 단계 오케스트레이션, 단계별 진행 상태 기록
│  ├─ srt_utils.py          # SRT 파싱/직렬화 + 타임코드 불변 검증
│  └─ steps/
│     ├─ step1_audio.py     # ① 오디오 추출
│     ├─ step2_whisper.py   # ② Whisper 자막
│     ├─ step3_correct.py   # ③ GPT 자막 교정
│     ├─ step4_scenes.py    # ④ 장면 감지 + 키프레임 추출
│     ├─ step5_analyze.py   # ⑤ 장면별 GPT 분석
│     └─ step6_merge.py     # ⑥ 메타데이터 통합
├─ static/
│  └─ index.html            # 업로드 → 진행률 → 결과 다운로드 단일 페이지
└─ outputs/                 # 작업별 산출물 (job_id 폴더, gitignore)
   └─ <job_id>/
      ├─ source.<ext>, audio.mp3, frames/scene_001.jpg ...
      ├─ original.srt, corrected.srt, metadata.json
```

## 파이프라인 단계별 설계

### ① 오디오 추출 (`step1_audio.py`)
- `ffmpeg -i source -vn -ac 1 -ar 16000 -b:a 64k audio.mp3`
- 모노 16kHz 64kbps로 압축해 Whisper API의 **25MB 업로드 제한** 대응 (약 50분 분량까지 커버). 초과 시 명확한 에러 메시지 반환.

### ② Whisper 자막 (`step2_whisper.py`)
- `whisper-1` 호출, `response_format="verbose_json"` 으로 세그먼트(시작/끝/텍스트) 수신
- 세그먼트를 `srt_utils`로 직렬화해 `original.srt` 저장 — 이후 절대 수정하지 않는 원본

### ③ GPT 자막 교정 (`step3_correct.py`) — 타임코드 보존이 핵심
- 입력: 세그먼트의 **텍스트만** `{인덱스: 텍스트}` 형태로 GPT에 배치 전달 (오탈자·맞춤법·띄어쓰기 교정, 문맥 유지 지시)
- 출력: JSON 강제(structured output)로 `{인덱스: 교정텍스트}` 수신 → 원본 타임코드에 그대로 재조립 → `corrected.srt`
- **검증 단계 내장**: 재조립 후 세그먼트 수와 모든 타임코드가 원본과 일치하는지 assert. 불일치 시 해당 배치 재시도, 최종 실패 시 원본 텍스트 유지(교정 포기가 타임코드 훼손보다 안전)
- 긴 영상 대응: 세그먼트를 50개 단위 배치로 분할 호출

### ④ 장면 감지 (`step4_scenes.py`)
- PySceneDetect `ContentDetector` (threshold .env로 조정 가능)로 장면 경계 `(start, end)` 목록 산출
- 각 장면의 중간 시점 프레임을 ffmpeg로 JPEG 추출 (`frames/scene_NNN.jpg`, 긴 변 768px 리사이즈로 토큰 절약)
- 장면이 하나도 감지되지 않으면 전체를 1개 장면으로 처리

### ⑤ 장면별 GPT 분석 (`step5_analyze.py`)
- 장면마다: 키프레임 이미지(base64) + 해당 시간 구간에 겹치는 **교정 자막 텍스트**를 GPT 비전 모델에 전달
- structured output으로 수신: `{ summary(장면 요약), visual_description(화면 묘사), objects/people(등장 요소), mood(분위기), keywords(키워드 배열) }`
- 장면 수가 많을 경우 동시 호출 수 제한(세마포어 3~5) + 실패 장면은 1회 재시도

### ⑥ 메타데이터 통합 (`step6_merge.py`)
- `metadata.json` 스키마:

```json
{
  "video": { "filename": "...", "duration_sec": 0, "resolution": "1920x1080", "fps": 0 },
  "pipeline": { "processed_at": "...", "whisper_model": "...", "gpt_model": "..." },
  "subtitles": { "original_srt": "original.srt", "corrected_srt": "corrected.srt", "segment_count": 0 },
  "scenes": [
    {
      "index": 1,
      "start": "00:00:00.000", "end": "00:00:12.340",
      "keyframe": "frames/scene_001.jpg",
      "subtitle_indexes": [1, 2, 3],
      "subtitle_text": "...",
      "analysis": { "summary": "...", "visual_description": "...", "objects": [], "mood": "...", "keywords": [] }
    }
  ]
}
```

## 웹 페이지 (FastAPI + 단일 HTML)

**API**
- `POST /api/jobs` — multipart 영상 업로드 → `{job_id}` 반환, `BackgroundTasks`로 파이프라인 비동기 실행
- `GET /api/jobs/{job_id}` — 현재 단계(1~6)·상태(진행중/완료/실패)·에러 메시지 반환 (잡 상태는 `outputs/<job_id>/status.json`에 기록 → 서버 재시작에도 유지)
- `GET /api/jobs/{job_id}/files/{name}` — `original.srt` / `corrected.srt` / `metadata.json` 다운로드

**`static/index.html`**
- 파일 선택 + 업로드 버튼 → 업로드 후 2초 간격 폴링으로 6단계 진행률 표시 (단계명 한국어 표기)
- 완료 시: 다운로드 링크 3개 + 장면별 분석 결과 미리보기 테이블(키프레임 썸네일, 시간, 요약)
- 실패 시: 어느 단계에서 왜 실패했는지 표시

## 구현 순서

1. **셋업**: `requirements.txt`, `.env.example`, `.gitignore`, 폴더 구조, ffmpeg 존재 확인
2. **`srt_utils.py`**: SRT 세그먼트 파싱/직렬화 + 타임코드 불변 검증 함수 (③의 안전장치 기반)
3. **① + ②**: 오디오 추출 → Whisper → `original.srt` 생성까지 CLI로 단독 실행 가능하게
4. **③**: GPT 교정 + 타임코드 검증 → `corrected.srt`
5. **④ + ⑤ + ⑥**: 장면 감지 → 키프레임 → GPT 분석 → `metadata.json`
6. **`pipeline.py` + FastAPI + `index.html`**: 전체 연결, 진행률 UI
7. **end-to-end 검증** (아래)

## 검증 방법

1. 짧은 샘플 영상(1~2분)으로 전체 파이프라인 실행
2. **타임코드 불변 검증**: `original.srt`와 `corrected.srt`의 타임코드를 전수 비교하는 체크 스크립트 실행 — 1개라도 다르면 실패
3. `metadata.json`이 스키마대로 생성되고 장면 수·자막 매핑이 올바른지 확인
4. 브라우저에서 업로드 → 진행률 표시 → 3개 파일 다운로드까지 수동 확인
5. 에러 경로 확인: API 키 누락 시 / 잘못된 파일 업로드 시 명확한 에러 표시
