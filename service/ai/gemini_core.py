"""Gemini 공통 호출 코어 (실제 Gemini 모드에서만 쓴다).

기존 tarot_ai.py의 모델 이름과 생성 설정(JSON 응답, response_schema, temperature 0.7)을 재사용한다.
기존 generate_tarot_reading은 내부 재시도 루프(최대 3회)가 있어 새 서비스에서 호출하지 않는다.
설치된 google-genai 3.8.0 확인 결과:
- HttpOptions.timeout 단위는 밀리초다.
- retry_options를 주지 않으면 동기 호출은 재시도하지 않는다. 그래도 attempts=1을 명시해 재시도를 막는다.
재시도는 AI_Module 한 곳에서만 한다.
"""
from __future__ import annotations

import json
from typing import Any

from service.ai.errors import AICallError
from service.ai.module import AIRequest
from service.ai.schemas import GEMINI_SCHEMAS

try:  # 기존 코드의 모델 설정을 그대로 쓴다.
    from tarot_ai import MODEL_NAME
except Exception:  # pragma: no cover
    MODEL_NAME = "gemini-3.5-flash-lite"


class GeminiClient:
    source = "gemini"

    def __init__(self, api_key: str, model: str = MODEL_NAME) -> None:
        if not api_key:
            raise AICallError("UPSTREAM", reason="CONFIG")
        self.api_key = api_key
        self.model = model

    def generate(self, request: AIRequest, timeout_s: float) -> dict[str, Any]:
        from google import genai
        from google.genai import errors, types

        client = genai.Client(
            api_key=self.api_key,
            http_options=types.HttpOptions(
                timeout=max(1, int(timeout_s * 1000)),
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        try:
            response = client.models.generate_content(
                model=self.model,
                contents=json.dumps(request.payload, ensure_ascii=False),
                config=types.GenerateContentConfig(
                    system_instruction=request.system_prompt,
                    temperature=0.7,
                    response_mime_type="application/json",
                    response_schema=GEMINI_SCHEMAS[request.purpose],
                ),
            )
        except errors.APIError as e:
            code = getattr(e, "code", None)
            if code == 429:
                raise AICallError("RATE_LIMITED", status=429) from None
            raise AICallError("UPSTREAM", status=code) from None
        except Exception as e:
            if isinstance(e, TimeoutError) or "timeout" in type(e).__name__.lower():
                raise AICallError("TIMEOUT") from None
            raise AICallError("UPSTREAM", reason="NETWORK") from None
        finally:
            client.close()
        text = getattr(response, "text", None)
        if not text:
            raise AICallError("EMPTY")
        try:
            data = json.loads(text)
        except ValueError:
            raise AICallError("INVALID_RESPONSE") from None
        if not isinstance(data, dict):
            raise AICallError("INVALID_RESPONSE")
        return data