# 구현 진행 기록 (해석 품질 + Gemini Live)

기준: 2026-12-13, 브랜치 `integration/love-arcana`. 설계 근거는 `docs/TAROT_INTERPRETATION_AUDIT.md`.
상태 표기: **완료**(실제 동작 확인) · **모의 검증**(가짜 모델·가짜 장치로만 확인) · **실제 API 검증 필요** · **미완료**.

## 커밋

| 커밋 | 내용 |
|---|---|
| `6b12107` | 이전 Codex 미커밋 작업 보존(함께 읽기, 기기 낭독, 1문 1답 Live). 커밋 전 pytest 386, 브라우저 8/8, 비밀 검사 통과 |
| `b2db0e3` | 해석 검수 문서. **B 조건(기존 버전) 기준 커밋** |
| `5e3ade1` | 공통 카드 지식, 해석 흐름 개선, 프롬프트 개정 |
| `70dc20a` | 연속 Live 상담, 상징 강조 함수 호출, 비교 도구 |

## Phase 1·2 해석 품질 — 완료(체험 모드), 실제 API 검증 필요(Gemini)

- `service/cards.py`: `card_story()`·`reading_lens()`가 도감, 체험 모드, Gemini 리딩, 이어지는 대화, Live에 같은 지식을 준다. 좌표는 보내지 않는다. 근거 수준 `BASIS = 관찰·원전·전통·후대·응용`, `usable()`은 후대·관찰 항목을 리딩에서 제외한다.
- `data/card_knowledge.json`: 대표 7장(별·달·연인·죽음·악마·탑·컵 2)에 `core`(카드 정체 문장), `story`, `misread`, `traditional_reversed`, 상징별 `role_in_card`, `modern_basis`, `applies_to` 반영. 원전 수정: 죽음의 쓰러진 왕, 컵 2 역위(§4 "Passion"), 컵 8 전통 의미, 악마 원전(축복의 반대·꼬리·지성).
- `data/card_meanings.json`: 지식이 있는 36장은 `symbols_ko`를 검수된 상징 이름으로 교체(컵의 "수트 의미 · 감정과 관계" 틀 제거). 7장과 컵 8은 요약 의미를 다시 씀. 나머지 42장은 그대로.
- `service/reading_content.py`: 카드 해석 = 자리와 방향 → 카드 정체 → (죽음·악마·탑은 오해 풀기) → 그림 관찰 → 원전 근거 → 카드 안의 역할 → 역방향 의미 → 내 상황. 우선순위로 문장을 고르고 문장 중간에서 자르지 않는다(600자). 상징은 주제(`applies_to`)로 고른다. 사랑 종합은 카드별 결론으로 만든다. 따옴표 뒤 조사 자동 처리(`josa`, ㄹ 받침 포함). 제목에 마지막 카드 이름을 넣지 않는다.
- `service/ai/prompts.py`: 해석 방법 블록(`READING_INTERPRETATION`) 추가, 상충 지시("짧고 다정하게", "장면을 한 번만", "상징은 질문용") 수정. 대화 프롬프트에 "왜"에 답하는 순서와 이해 못 했을 때 다시 설명하기 추가. `interpretation` 한도 400 → 600.
- `web/js/atlas.js`·`reader.js`: 카드 개요에 `story`·`misread`, 상징에 "카드 안에서"와 근거 표시. 함께 읽기 자막이 `관찰 → 원전 → 역할 → (근거 있을 때만) 오늘의 관점` 순서.
- 브라우저 확인: 1280px 도감에서 별·두 물병, 죽음 개요를 기준 커밋(8012)과 현재(8011)로 비교. 원전 근거와 역할 줄, 오해 풀기가 보이는 것을 확인했다.
- 테스트: `tests/test_interpretation_quality.py`(22개) — 7장 필드, 좌표 미전송, 해석에 관찰·원전·역할 포함, 카드가 바뀌면 종합이 바뀜, 무서운 카드 이름이 제목에 없음, 조사 오류 없음.

## Phase 3 실제 Gemini 비교 — 실제 API 검증 필요

- 도구: `scripts/compare_interpretation.py` (기본은 미리보기만. `--execute`, 기록은 `git rev-parse --git-path info/interpretation-compare-2026-12-13`, 상한 6회). B는 `b2db0e3` 작업 트리가 필요하다: `git worktree add --detach <경로> b2db0e3`.
- 실행(승인 범위, gemini-3.5-flash-lite, 재시도 없음): 1차 6회 모두 실패(연결 끊김 3, HTTP 503 3). 2차 6회 중 **성공 1회(free·C)**, 나머지는 연결 끊김 2, 503 3. 실패 기록은 `attempt1_failed/`에 보존.
- 성공한 C(새 프롬프트 + 기존 입력) 관찰: 연인 카드의 시선을 그림과 **반대로** 설명했다(오른쪽 사람이 위를 본다고 함, 실제는 왼쪽). 원전 근거 없이 "화합과 균형", "단단하던 틀" 같은 일반 표현. 입력에 원전·역할이 없으면 프롬프트만으로는 "왜"를 설명하지 못한다는 근거 1건. B·D가 없어 비교 결론은 내릴 수 없다.
- 남은 일: B·C·D 6회 재실행(모델 수요가 낮은 시간대). 입력 약 4.1천 토큰, 출력 약 1천 토큰(실측 1회), 1회 약 $0.004.

## Phase 4·5 Gemini Live — 모의 검증, 실제 API 검증 필요

- `service/routers/live.py`: 한 소켓·한 Live 세션에서 여러 턴. 첫 메시지 `{conversation_token, guide}`, 이후 `{"type":"next","guide":{...}}` 또는 `"close"`. 세션 5분, 대기 90초, 발화 20초, 세션당 호출 예산 1회(동시 2개 한도 공유). 카드가 바뀌면 그 카드의 지식만 `[화면 안내]`로 넣는다.
- 함수 호출: `highlight_symbol(position, symbol_id)`, `clear_highlight(position)`. 서버가 배열의 카드와 `verified_symbols`로 확인하고, 통과한 것만 결과의 `focus`로 보낸다. 브라우저는 로컬 좌표로 강조한다(`reader.highlight` → `atlas guide.select`). 지금 보고 있는 카드가 아닌 강조는 무시한다.
- 안전: 답 음성은 입력 전사의 위기·연락 거절 검사와 출력 전사의 금지 표현 검사(`BLOCKED_OUTPUT`)를 마친 뒤에만 보낸다. 걸리면 재생하지 않고 텍스트 대화로 넘긴다. 한계: 금지 표현 목록은 단어 일치라 모든 부적절한 답을 막지 못하고, 버퍼링 때문에 첫 소리까지 답 전체 생성 시간만큼 기다린다.
- 끼어들기: 답 재생 중 "이어서 말하기"를 누르면 재생을 멈추고 남은 음성을 버린다(순번으로 늦은 재생도 막음). 카드를 넘겨도 세션은 유지한다.
- 테스트: `tests/test_live_voice.py` 8개(여러 턴, 잘못된 강조 거절, 금지 표현 미재생, 세션 시간 제한 포함), `tests/js/live.html`(같은 소켓 두 턴, AI 강조 적용, 마이크 해제). 모두 가짜 세션·가짜 마이크다.
- **실제 연결 결과(승인 범위 안, 성공 세션 0)**: 이 키의 `models.list`(29개)에 `bidiGenerateContent` 지원 모델이 없다. 연결 시도 7회: `gemini-4-live`·`gemini-3.8-live`·`gemini-live-2.5-flash-preview`·`gemini-2.5-flash-native-audio-preview-09-2025`가 HTTP 404 또는 연결 끊김. 코드 기본값 `gemini-4-live`는 공식 문서로 확인하지 못했다. **실제 Live는 아직 한 번도 연결되지 않았다.**
- 다음 단계: (1) AI Studio에서 이 프로젝트의 Live 모델 접근과 정확한 모델 ID 확인 → `GEMINI_LIVE_MODEL`로 지정. (2) 함수 호출 응답 형식(`tool_call`, `send_tool_response`)을 실제 모델로 확인. (3) Windows 음성합성 한국어 WAV로 자동 시험 → 사용자 실제 마이크 시험. (4) 지연·전사 정확도·강조와 음성의 순서 기록.

## 미완료

- 나머지 29장(메이저 16, 컵 13)의 새 필드와 원전 재대조, 완드·소드·펜타클 42장 해설과 핫스팟. 좌표는 원본에서 사람이 재야 하므로 이번에 만들지 않았다.
- 신규 상징 후보(달의 방울, 죽음의 왕과 네 사람, 악마의 꼬리·얼굴, 탑의 바위, 컵 2의 발) 좌표 검수.
- 사랑 리딩의 실천·대화 예시는 아직 주제 템플릿(`reading_guidance.love_guidance`)이 정한다.
- `후대`로 표시한 독법의 출처 확인.

## 실행

```powershell
$env:DISABLE_EXTERNAL_AI="1"; $env:AI_MODE="stub"
.\..\2026-kusj-proj-team07\.venv\Scripts\python.exe -B -m pytest -q -o addopts=
.\..\2026-kusj-proj-team07\.venv\Scripts\python.exe -B tests\js\run_browser_checks.py
```

검증 시점: pytest 411 통과, 브라우저 8/8 통과(외부 AI 차단).