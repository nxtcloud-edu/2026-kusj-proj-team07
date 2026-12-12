# 2026-kusj-proj-team07

대학생 대상 개인화 타로 연애 서비스의 개발 저장소입니다.

현재 `feature/full-mvp`는 **첫 사용자 흐름**까지 구현되어 있습니다. 브랜치 이름과 달리 전체 개인화 서비스가 완료된 것은 아닙니다.

- 구현: 15문항·3축 분석, 8종 캐릭터, 결과 화면, localStorage 저장/복원, 재검사와 초기화, 프로필 검증 API.
- 보존: 기존 카드 목록·타로 API·`/demo`. 실제 Gemini 응답은 이번 로컬 검증에서 호출하지 않았습니다.
- 미구현: 프로필을 반영한 타로·응원·코스 추천, 활동 선호 편집 화면. 홈의 해당 항목은 준비 중입니다.

## 실행 (Windows PowerShell)

```powershell
cd "C:\Users\wnsld\학교\2026-2\심층학습\2026-kusj-proj-team07"
# .venv가 없는 새 환경에서만 생성 및 설치
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:DISABLE_EXTERNAL_AI = "1"
.\.venv\Scripts\python.exe -m uvicorn service.main:app --host 127.0.0.1 --port 8000
```

기존 `.venv`가 준비되어 있으면 환경변수 설정과 마지막 서버 실행 명령만 실행하면 됩니다.

- 웹 화면: http://127.0.0.1:8000/
- API 문서: http://127.0.0.1:8000/docs
- 기존 데모: http://127.0.0.1:8000/demo
- 종료: 서버 터미널에서 Ctrl+C

위 명령은 `.env`에 실제 키가 있어도 통합 앱의 타로 생성 요청을 503으로 차단합니다. 테스트와 프로필 기능에는 키가 필요 없습니다. 차단 모드는 통합 앱(`service.main:app`)에 적용되며 직접 실행하는 수동 연결 검사나 `tarot_api:app`에는 적용되지 않습니다.

프로필은 같은 브라우저의 **같은 주소·포트**에 저장됩니다. `localhost`와 `127.0.0.1`은 별개이며 저장소 삭제·차단·시크릿 모드 종료 시 복원되지 않을 수 있습니다.

## 검증

```powershell
# pytest 내부에서 실제 Gemini 및 외부 소켓 연결을 차단
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe tests\js\run_browser_checks.py
.\.venv\Scripts\python.exe -m pip check
```

브라우저 검사는 설치된 Chrome 또는 Edge를 별도 임시 프로필로 실행하고 로컬 서버를 자동 종료합니다. 15문항 진행, 저장·새로고침 복원, 초기화, 손상된 프로필, 재검사 및 저장소 차단을 검사합니다. 실제 연결 검사 `scripts/live_gemini_check.py`는 유료 호출이 가능한 수동 도구이며 자동 검사에 포함되지 않습니다.
