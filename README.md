# 🎬 영상 자동 분석 파이프라인

영상 파일 1개를 업로드하면 **자막 생성 → GPT 교정 → 장면 감지 → 장면별 GPT 분석**까지 자동으로 수행하고, 결과를 웹에서 확인·다운로드할 수 있는 로컬 웹 애플리케이션입니다. 컷 편집(구간/장면 단위) 기능도 내장되어 있습니다.

| 입력 | 출력 |
|---|---|
| 영상 파일 1개 (mp4 · mov · mkv · avi · webm · wmv · m4v) | `original.srt` 원본 자막 · `corrected.srt` 교정 자막 · `metadata.json` 장면 메타데이터 · `edited.mp4` 컷 편집본(선택) |

## 주요 기능

### 1. 업로드 & 분석 언어 선택

파일을 업로드할 때 GPT 분석 결과 언어(한국어/English)를 선택할 수 있습니다. 자막은 번역하지 않고 원래 언어를 유지하며, 장면 분석 결과(요약·키워드 등)만 선택한 언어로 생성됩니다.

![업로드 화면](docs/screenshots/01_upload.png)

### 2. 구간 컷 편집 (분석 전·중·후 언제든)

업로드 직후 플레이어에서 구간을 지정해 **원하는 구간만 분석**하거나, 분석과 무관하게 **선택 구간만 잘라낸 MP4를 내보낼** 수 있습니다. 이 카드는 항상 화면에 남아 있어 계속 수정할 수 있습니다.

![구간 컷 편집](docs/screenshots/02_trim.png)

### 3. 실시간 진행 상황 (접을 수 있는 카드)

전체 진행률 바 + 단계별 진행률(자막 교정 배치, 키프레임 추출, 장면 분석은 실제 n/m 카운트)을 표시합니다. 제목의 화살표로 접고 펼 수 있으며, 완료되면 자동으로 접힙니다.

![진행 상황](docs/screenshots/03_progress.png)

### 4. 장면 단위 컷 편집

감지된 장면을 체크박스로 남기거나 제외하고, 선택한 장면만 이어붙인 MP4를 내보냅니다. 장면을 클릭하면 해당 구간부터 재생됩니다.

![장면 단위 컷 편집](docs/screenshots/04_scene_edit.png)

### 5. 자막 교정 전/후 비교

교정 전후를 단어 단위 diff(삭제=빨강 취소선, 추가=초록)로 비교합니다. **타임코드는 절대 변경되지 않습니다.**

![자막 교정 전/후](docs/screenshots/05_diff.png)

### 6. 장면별 분석 미리보기 & 결과 다운로드

장면별 키프레임 썸네일, GPT 요약·화면 묘사·분위기·키워드를 표로 보여주고, 맨 아래에서 모든 산출물을 다운로드합니다.

![장면별 분석](docs/screenshots/06_scenes.png)
![결과 다운로드](docs/screenshots/07_downloads.png)

## 파이프라인 구조

```
영상 업로드 → (선택) 구간 컷 → ① 오디오 추출 (ffmpeg, 모노 16kHz 64kbps)
                              → ② Whisper 자막 생성 (OpenAI whisper-1 → original.srt)
                              → ③ GPT 자막 교정 (텍스트만 교정, 타임코드 보존 → corrected.srt)
                              → ④ 장면 감지 (PySceneDetect) + 키프레임 추출 (ffmpeg)
                              → ⑤ 장면별 GPT 분석 (키프레임 이미지 + 자막 → GPT 비전)
                              → ⑥ 메타데이터 통합 (metadata.json)
```

### 핵심 제약: 타임코드 보존

③ 교정 단계는 GPT에 **세그먼트 텍스트만** 전달하고, 응답을 **원본 타임코드에 그대로 재조립**합니다. 재조립 후 `app/srt_utils.py`의 `verify_timecodes_unchanged()`가 세그먼트 수와 모든 타임코드를 전수 검증하며, 교정 실패 시 해당 배치는 원본 텍스트를 유지합니다(교정 포기가 타임코드 훼손보다 안전).

```bash
# 별도 검증 스크립트
python scripts/check_timecodes.py outputs/<job_id>
```

## 설치

### 요구 사항

- Python 3.11+
- [ffmpeg](https://ffmpeg.org/) (ffprobe 포함) — `winget install Gyan.FFmpeg`
- OpenAI API 키

### 설정

```bash
# 1. 가상환경 + 의존성
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 2. 환경 변수
copy .env.example .env
# .env 파일을 열어 OPENAI_API_KEY 입력
```

`.env` 설정 항목:

| 키 | 기본값 | 설명 |
|---|---|---|
| `OPENAI_API_KEY` | (필수) | OpenAI API 키 |
| `GPT_MODEL` | `gpt-4o` | 자막 교정·장면 분석 모델 |
| `WHISPER_MODEL` | `whisper-1` | 자막 생성 모델 |
| `SCENE_THRESHOLD` | `27.0` | 장면 감지 민감도 (낮을수록 잘게 분할) |
| `MAX_CONCURRENCY` | `3` | 장면 분석 동시 호출 수 |
| `FFMPEG_BIN` / `FFPROBE_BIN` | `ffmpeg` / `ffprobe` | PATH에 없으면 절대 경로 지정 |

## 실행

```bash
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

브라우저에서 **http://127.0.0.1:8000** 접속.

> 오디오 압축(모노 16kHz 64kbps) 기준으로 약 **50분 이내** 영상까지 처리할 수 있습니다 (Whisper API 25MB 제한).

## API

| 메서드 | 경로 | 설명 |
|---|---|---|
| `POST` | `/api/jobs` | 영상 업로드 (multipart `file`, `language`=ko\|en) → `{job_id}` |
| `POST` | `/api/jobs/{id}/start` | 분석 시작. `{"ranges": [[시작,끝], ...]}` 지정 시 해당 구간만 잘라 분석 |
| `GET` | `/api/jobs/{id}` | 진행 상황 (단계·진행률·에러) |
| `GET` | `/api/jobs/{id}/source` | 원본(또는 트리밍된) 영상 스트리밍 |
| `POST` | `/api/jobs/{id}/edit` | 컷 편집 시작. `{"ranges": [[시작,끝], ...]}` → `edited.mp4` |
| `GET` | `/api/jobs/{id}/edit` | 컷 편집 상태 |
| `GET` | `/api/jobs/{id}/files/{name}` | 산출물 다운로드 (`original.srt`, `corrected.srt`, `metadata.json`, `audio.mp3`, `edited.mp4`) |
| `GET` | `/api/jobs/{id}/frames/{name}` | 장면 키프레임 썸네일 |

## metadata.json 구조

```json
{
  "video": { "filename": "...", "duration_sec": 0, "resolution": "1920x1080", "fps": 0 },
  "pipeline": { "processed_at": "...", "whisper_model": "...", "gpt_model": "...", "output_language": "ko" },
  "subtitles": { "original_srt": "original.srt", "corrected_srt": "corrected.srt", "segment_count": 0 },
  "scenes": [
    {
      "index": 1,
      "start": "00:00:00.000", "end": "00:00:06.000",
      "start_sec": 0.0, "end_sec": 6.0,
      "keyframe": "frames/scene_001.jpg",
      "subtitle_indexes": [1, 2],
      "subtitle_text": "...",
      "analysis": {
        "summary": "...", "visual_description": "...",
        "objects": [], "mood": "...", "keywords": []
      }
    }
  ]
}
```

## 프로젝트 구조

```
PROJECT/
├─ app/
│  ├─ main.py               # FastAPI 라우터 (업로드/시작/상태/편집/다운로드)
│  ├─ pipeline.py            # ①~⑥ 오케스트레이션, 진행 상태 기록
│  ├─ edit.py                # 컷 편집 (ffmpeg trim+concat)
│  ├─ srt_utils.py           # SRT 파싱/직렬화 + 타임코드 불변 검증
│  ├─ config.py              # .env 로딩
│  ├─ openai_client.py
│  └─ steps/
│     ├─ step1_audio.py      # ① 오디오 추출
│     ├─ step2_whisper.py    # ② Whisper 자막
│     ├─ step3_correct.py    # ③ GPT 자막 교정 (ko/en 프롬프트)
│     ├─ step4_scenes.py     # ④ 장면 감지 + 키프레임
│     ├─ step5_analyze.py    # ⑤ 장면별 GPT 분석 (ko/en 프롬프트)
│     └─ step6_merge.py      # ⑥ 메타데이터 통합
├─ static/index.html         # 단일 페이지 UI
├─ scripts/
│  ├─ check_timecodes.py     # 원본/교정 SRT 타임코드 전수 비교
│  ├─ inspect_job.py         # 잡 산출물 요약 출력
│  └─ capture_screenshots.py # README 스크린샷 자동 캡처 (Playwright)
├─ outputs/<job_id>/         # 작업별 산출물 (자동 생성)
├─ requirements.txt
├─ .env.example
└─ PLAN.md                   # 구현 계획 문서
```

## 작업 상태 저장

잡 상태는 `outputs/<job_id>/status.json`에 기록되어 서버를 재시작해도 유지됩니다. 업로드된 영상·중간 산출물도 같은 폴더에 보관되므로, 공간이 부족하면 오래된 잡 폴더를 삭제하면 됩니다.
