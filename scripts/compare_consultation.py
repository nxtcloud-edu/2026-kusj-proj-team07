"""Run the same synthetic consultation before and after a change.

The default prints the scenarios without network access. --stub runs the local
rules, and --execute explicitly reserves one real call per case and phase.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.consultation_cases import CHANGE, STAR, request

DRAFT = "짝사랑하는 사람이 내일 발표해요. 부담 없는 응원 문장을 한 문장 써 주세요."
ONE_SIDED = "상대가 답장은 잘하는데 늘 저만 먼저 연락해요. 계속 제가 먼저 연락해야 할까요?"
NEW_FACT = "이번에는 상대가 먼저 토요일에 만나자고 했어요. 시간은 아직 안 정했어요. 이 경우에도 제가 기다리는 게 좋을까요?"


DATING_DRAFT = "썸 타는 사람과 토요일에 만나기로 했는데 시간은 아직 안 정했어요. 상대가 편한 시간을 묻는 답장을 한 문장 써 주세요."
CONFLICT_DRAFT = "연인과 약속 변경을 미리 말하지 않은 일로 다퉜어요. 제 서운함을 전하되 상대를 탓하지 않는 메시지를 써 주세요."


def scenarios(suite="relationship"):
    core = [
        ("draft", request(DATING_DRAFT if suite == "relationship" else DRAFT, help_goal="message")),
        ("same_question_star", request(ONE_SIDED, STAR)),
        ("same_question_tower", request(ONE_SIDED, CHANGE)),
        ("followup_update", {"message": NEW_FACT, "mode": "question", "after": "same_question_star"}),
    ]
    if suite in ("extended", "relationship"):
        extra = ("conflict_draft", {**request(CONFLICT_DRAFT, help_goal="message"),
                                   "topic_id": "couple"}) if suite == "relationship" else (
            "sparse_draft", request("같은 동아리 사람이 내일 면접을 봐요. 짧은 응원 메시지를 써 주세요.", help_goal="message"))
        core.extend([
            extra,
            ("followup_correction", {"message": "정정할게요. 답장을 잘한다는 건 빨리 온다는 뜻이 아니었어요. 답장까지 이틀 걸리지만 내용은 성의 있어요. 답장 속도로 마음을 판단해도 될까요?",
                                     "mode": "question", "after": "same_question_star"}),
        ])
    return core


class RecordedClient:
    """Keep the test on the production AI boundary and persist attempts before dispatch."""

    def __init__(self, delegate, directory=None, limit=4, retry=False):
        self.delegate = delegate
        self.source = delegate.source
        self.directory = directory
        self.case = None
        self.attempt = None
        self.limit = limit
        self.retry = retry
        self.used = 0

    def generate(self, ai_request, timeout_s):
        from service.ai.errors import AICallError

        if self.attempt is not None:
            raise AssertionError("The application attempted an extra evaluation call")
        attempts = []
        for index in range(2 if self.retry else 1):
            if self.used >= self.limit:
                raise AICallError("RATE_LIMITED", reason="EVALUATION_BUDGET")
            self.used += 1
            if self.directory is not None:
                marker = self.directory / (self.case + f".{index + 1}.reserved")
                with marker.open("x", encoding="utf-8") as file:
                    file.write("attempt reserved before dispatch")
            current = {
                "purpose": ai_request.purpose,
                "model": getattr(self.delegate, "model", None),
                "prompt_sha256": hashlib.sha256(ai_request.system_prompt.encode("utf-8")).hexdigest(),
            }
            attempts.append(current)
            started = time.monotonic()
            try:
                raw = self.delegate.generate(ai_request, timeout_s)
                current["generated"] = raw
                return raw
            except AICallError as error:
                current["error"] = error.details()
                if not (self.retry and index == 0 and error.retryable and self.used < self.limit):
                    raise
                time.sleep(1)
            finally:
                current["elapsed_s"] = round(time.monotonic() - started, 3)
                self.attempt = {**current, "calls": len(attempts), "attempts": attempts}


def evaluate(delegate, directory=None, suite="core", retry=False):
    from service import conversation, reading
    from service.ai.module import AIConfig, AIModule
    from service.services import ai_flow

    cases = scenarios(suite)
    recorder = RecordedClient(delegate, directory, len(cases), retry)
    engine = AIModule(recorder, AIConfig(max_attempts=1))
    results = []
    initial = {}
    with patch.object(ai_flow, "ai_module_factory", return_value=engine):
        for name, payload in cases:
            if recorder.used >= recorder.limit:
                results.append({"case": name, "skipped": "Evaluation budget consumed", "attempt": None})
                continue
            recorder.case = name
            recorder.attempt = None
            if payload.get("after"):
                original = initial.get(payload["after"])
                if not original or original["ai_source"] != delegate.source or not original.get("conversation_token"):
                    results.append({"case": name, "skipped": "No first answer from the expected source", "attempt": None})
                    continue
                status, result = conversation.handle({
                    "schema_version": "1", "conversation_token": original["conversation_token"],
                    "message": payload["message"], "mode": payload["mode"],
                })
                if result.get("conversation_token"):
                    original["conversation_token"] = result["conversation_token"]
            else:
                status, result = reading.handle("love", payload, guest=True)
                initial[name] = result
            item = {
                "case": name, "status": status, "source": result.get("ai_source"),
                "error": result.get("error"), "reading": result.get("reading"), "reply": result.get("reply"),
                "attempt": recorder.attempt,
            }
            if directory is not None:
                (directory / (name + ".json")).write_text(
                    json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            results.append(item)
    return results


def run_real(phase, env_file, suite):
    if not phase:
        raise SystemExit("--execute에는 --phase before 또는 after가 필요합니다.")
    from dotenv import dotenv_values

    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not key:
        key = (dotenv_values(env_file, interpolate=False).get("GEMINI_API_KEY") or "").strip()
    if not key or key == "YOUR_API_KEY":
        raise SystemExit("유효한 프로젝트 키를 찾지 못해 호출하지 않았습니다.")
    git_dir = subprocess.check_output(
        ["git", "rev-parse", "--git-common-dir"], cwd=ROOT, text=True
    ).strip()
    evidence = {"core": "consultation-comparison-v1", "extended": "consultation-comparison-v2",
                "relationship": "consultation-relationships"}[suite]
    directory = (ROOT / git_dir).resolve() / "info" / evidence / phase
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.glob("*.reserved")):
        raise SystemExit("이 단계의 호출 기록이 이미 있습니다.")
    # 동일 Git 저장소의 다른 작업 트리에서도 같은 예산 기록을 사용한다.
    lock = directory / "run.lock"
    with lock.open("x", encoding="utf-8"):
        pass
    try:
        os.environ.update(GEMINI_API_KEY=key, AI_MODE="gemini", DISABLE_EXTERNAL_AI="0")
        from service.ai.gemini_core import GeminiClient

        return evaluate(GeminiClient(key), directory, suite, retry=suite != "core")
    finally:
        lock.unlink()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--stub", action="store_true")
    modes.add_argument("--execute", action="store_true")
    cli.add_argument("--suite", choices=("core", "extended", "relationship"), default="relationship")
    cli.add_argument("--phase", choices=("before", "after"))
    cli.add_argument("--env-file", type=Path, default=ROOT / ".env")
    args = cli.parse_args()
    if args.execute:
        output = run_real(args.phase, args.env_file, args.suite)
    elif args.stub:
        from service.ai.stub import StubAIClient

        output = evaluate(StubAIClient(), suite=args.suite)
    else:
        output = {"real_calls": 0, "scenarios": scenarios(args.suite)}
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
