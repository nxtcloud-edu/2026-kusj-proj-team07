"""Gemini 공통 호출 코어 (실제 Gemini 모드에서만 쓴다).

기존 tarot_ai.py의 모델 이름과 생성 설정(JSON 응답, response_schema, temperature 0.7)을 재사용한다.
기존 타로와 신규 리딩 모두 동일한 호출 예산을 적용한다.
설치된 google-genai 3.8.0 확인 결과:
- HttpOptions.timeout 단위는 밀리초다.
- retry_options를 주지 않으면 동기 호출은 재시도하지 않는다. 그래도 attempts=1을 명시해 재시도를 막는다.
재시도는 AI_Module 한 곳에서만 한다.
"""
from __future__ import annotations

import json
from collections import deque
from threading import Lock
from time import monotonic
from contextlib import contextmanager
from typing import Any

from service.ai.errors import AICallError
from service.ai.stream import collect, publish
from service.ai.module import AIRequest
from service.ai.schemas import GEMINI_SCHEMAS

try:  # 기존 코드의 모델 설정을 그대로 쓴다.
    from tarot_ai import MODEL_NAME
except Exception:  # pragma: no cover
    MODEL_NAME = "gemini-3.5-flash-lite"


class CallBudget:
    """단일 프로세스 기준. 재시도와 실패도 한 번씩 차감한다."""
    def __init__(self):
        self.lock = Lock()
        self.calls = deque()
        self.active = 0

    @contextmanager
    def permit(self):
        with self.lock:
            now = monotonic()
            while self.calls and self.calls[0] <= now-86400:
                self.calls.popleft()
            if self.active >= 2 or len(self.calls)>=100 or sum(t>now-60 for t in self.calls)>=8:
                raise AICallError("RATE_LIMITED",reason="LOCAL_LIMIT")
            self.active += 1
            self.calls.append(now)
        try:
            yield
        finally:
            with self.lock:
                self.active -= 1


BUDGET = CallBudget()


def model_payload(request: AIRequest) -> dict:
    """서명된 원본은 보존하고, 사전 응답의 추측을 다음 턴에 사실처럼 재주입하지 않는다."""
    payload = request.payload
    if request.purpose not in ("prepare", "reading_love", "conversation"):
        return payload
    context = payload["context"] if request.purpose == "conversation" else payload
    if request.purpose == "conversation" and context.get("reading_kind") == "love":
        # 이전 조언을 검토할 수 있도록 남기되, 누가 말했는지와 순서를 분리한다.
        history = payload.get("history", [])
        reader = [{**{k: v for k, v in turn.items() if k != "user"}, "turn": i}
                  for i, turn in enumerate(history, 1)]
        users = [{"turn": i, "user": turn["user"]} for i, turn in enumerate(history, 1)]
        payload = {k: v for k, v in payload.items() if k not in ("history", "message", "created")}
        payload.update(reader_history=reader, history=users, message=request.payload["message"])
    key = "history" if request.purpose == "prepare" else "pre_reading"
    turns = context.get(key)
    if not turns:
        return payload
    dialogue = []
    for turn in turns:
        assistant = turn["assistant"]
        item = {"user": turn["user"]}
        if assistant.get("clarification"):
            item["reader_question"] = assistant["clarification"]
        dialogue.append(item)
    dialogue[-1]["reader_focus"] = turns[-1]["assistant"]["focus"]
    filtered = {**context, key: dialogue}
    return {**payload, "context": filtered} if request.purpose == "conversation" else filtered


def model_contents(request):
    """첫 대화형 연애 리딩에만 로컬 원본을 첨부한다. 외부 URL이나 사용자 파일은 읽지 않는다."""
    from service.card_images import manifest, DATA_DIR
    from google.genai import types

    payload = model_payload(request)
    text = json.dumps(payload, ensure_ascii=False)
    if request.purpose != "reading_love" or not payload.get("pre_reading"):
        return text
    root = (DATA_DIR.parent / "web/img/cards").resolve()
    parts = [text]
    for card in payload["cards"][:3]:
        entry = manifest()["cards"].get(card["card_id"])
        if not entry:
            continue
        try:
            path = (root / entry["file"]).resolve()
            if path.parent != root or path.suffix.lower() != ".jpg" or path.stat().st_size > 2000000:
                continue
            raw = path.read_bytes()
        except OSError:
            continue
        if raw.startswith(b"\xff\xd8"):
            parts.extend([f"정방향 원본 {card['position']} · {card['card_id']}",
                          types.Part.from_bytes(data=raw, mime_type="image/jpeg")])
    return parts if len(parts) > 1 else text


def provider_response_schema(request):
    from service.ai.schemas import GeminiConversationDraftSchema, GeminiLoveDraftSchema
    from service.consultation_quality import reading_requests_draft, requests_draft

    if request.purpose == "reading_love" and reading_requests_draft(request.payload):
        return GeminiLoveDraftSchema
    if (request.purpose == "conversation"
            and request.payload.get("context", {}).get("reading_kind") == "love"
            and requests_draft(request.payload.get("message", ""))):
        return GeminiConversationDraftSchema
    return GEMINI_SCHEMAS[request.purpose]


class GeminiClient:
    source = "gemini"

    def __init__(self, api_key: str, model: str = MODEL_NAME) -> None:
        if not api_key:
            raise AICallError("UPSTREAM", reason="CONFIG")
        self.api_key = api_key
        self.model = model

    def generate(self, request: AIRequest, timeout_s: float) -> dict[str, Any]:
        from service.ai.factory import resolve_mode
        if resolve_mode()[0]!="gemini":
            raise AICallError("UPSTREAM",reason="BLOCKED")
        with BUDGET.permit():
            return self._generate(request,timeout_s)

    def _generate(self,request,timeout_s):
        import os

        lambda_name = os.getenv("AWS_LAMBDA_FUNCTION")

        if request.purpose == "reading_date" and lambda_name:
            import boto3
            from botocore.config import Config
            from botocore.exceptions import ReadTimeoutError, ConnectTimeoutError

            try:
                client = boto3.client(
                    "lambda",
                    region_name=os.getenv("AWS_REGION", "us-east-1"),
                    config=Config(
                        connect_timeout=2,
                        read_timeout=max(1, timeout_s - 2),
                        retries={"total_max_attempts": 1},
                    ),
                )

                payload = {
                    "action": "reading_date",
                    "input": model_payload(request),
                    "system": request.system_prompt,
                    "schema": provider_response_schema(request).model_json_schema(),
                }

                response = client.invoke(
                    FunctionName=lambda_name,
                    InvocationType="RequestResponse",
                    Payload=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                )

                if response.get("FunctionError"):
                    raise AICallError("UPSTREAM", reason="LAMBDA_ERROR")

                result = json.loads(response["Payload"].read())

                if not result.get("success"):
                    if result.get("errorStatus") == 429:
                        raise AICallError("RATE_LIMITED", status=429)
                    raise AICallError("UPSTREAM", reason="LAMBDA_FAILED")

                data = result.get("result")

                if not isinstance(data, dict):
                    raise AICallError("INVALID_RESPONSE")

                return data

            except AICallError:
                raise
            except (ReadTimeoutError, ConnectTimeoutError):
                raise AICallError("TIMEOUT") from None
            except Exception:
                raise AICallError("UPSTREAM", reason="LAMBDA_ERROR") from None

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
            params = dict(
                model=self.model,
                contents=model_contents(request),
                config=types.GenerateContentConfig(
                    system_instruction=request.system_prompt,
                    temperature=0.7, max_output_tokens=4096,
                    response_mime_type="application/json",
                    response_schema=provider_response_schema(request),
                ),
            )
            if publish.get() and request.purpose in ("prepare", "conversation"):
                text = collect(client.models.generate_content_stream(**params), request.purpose, timeout_s)
            else:
                text = client.models.generate_content(**params).text
        except AICallError:
            raise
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
        if not text:
            raise AICallError("EMPTY")
        try:
            data = json.loads(text)
        except ValueError:
            raise AICallError("INVALID_RESPONSE") from None
        if not isinstance(data, dict):
            raise AICallError("INVALID_RESPONSE")
        return data