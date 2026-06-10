"""OpenAI 클라이언트 생성 (키 누락 시 한국어 안내)"""
from openai import OpenAI

from app.config import OPENAI_API_KEY


def get_client() -> OpenAI:
    if not OPENAI_API_KEY:
        raise RuntimeError(
            "OPENAI_API_KEY가 설정되지 않았습니다. 프로젝트 폴더의 .env 파일에 키를 입력해 주세요."
        )
    return OpenAI(api_key=OPENAI_API_KEY)
