"""README용 스크린샷 캡처: 데모 영상으로 전체 흐름을 실행하며 각 화면을 저장.

사용법: python scripts/capture_screenshots.py <데모영상경로>
서버(127.0.0.1:8000)가 실행 중이어야 한다.
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"


def main():
    video = sys.argv[1]
    OUT.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 900, "height": 900})
        page.goto(BASE)

        # 1. 업로드 화면
        page.screenshot(path=str(OUT / "01_upload.png"))

        # 2. 업로드 → 구간 컷 편집 카드 (구간 1개 추가한 상태)
        page.set_input_files("#fileInput", video)
        page.click("#uploadBtn")
        page.wait_for_selector("#trimCard:not(.hidden)", timeout=30000)
        page.wait_for_function("document.getElementById('trimPlayer').readyState >= 1")
        page.evaluate("document.getElementById('trimPlayer').currentTime = 2.0")
        page.click("#setStartBtn")
        page.evaluate("document.getElementById('trimPlayer').currentTime = 9.0")
        page.click("#setEndBtn")
        page.click("#addRangeBtn")
        page.locator("#trimCard").screenshot(path=str(OUT / "02_trim.png"))

        # 3. 전체 영상 분석 시작 → 진행 상황 (실행 중 캡처)
        page.click("#startFullBtn")
        page.wait_for_selector("#progressCard:not(.hidden)", timeout=30000)
        page.wait_for_function(
            "[...document.querySelectorAll('#stepList li')].some(li => li.classList.contains('running'))",
            timeout=60000,
        )
        page.wait_for_timeout(1500)
        page.locator("#progressCard").screenshot(path=str(OUT / "03_progress.png"))

        # 4. 완료 대기 → 결과 화면들
        page.wait_for_selector("#resultCard:not(.hidden)", timeout=300000)
        page.wait_for_timeout(1000)
        page.locator("#editCard").screenshot(path=str(OUT / "04_scene_edit.png"))
        page.locator("#diffCard").screenshot(path=str(OUT / "05_diff.png"))
        page.locator("#sceneCard").screenshot(path=str(OUT / "06_scenes.png"))
        page.locator("#resultCard").screenshot(path=str(OUT / "07_downloads.png"))

        # 5. 장면 단위 컷 편집 데모: 장면 하나 제외한 상태
        page.evaluate("document.querySelectorAll('#editList li input')[1].click()")
        page.wait_for_timeout(300)
        page.locator("#editCard").screenshot(path=str(OUT / "04_scene_edit.png"))

        browser.close()
    print("저장 완료:", ", ".join(f.name for f in sorted(OUT.glob("*.png"))))


if __name__ == "__main__":
    main()
