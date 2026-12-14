"""모든 테스트에 적용되는 안전장치.

실제 Gemini, AWS, 외부 네트워크 호출을 막는다. marker에 의존하지 않는다.
- GEMINI_API_KEY 환경변수를 제거한다.
- 루프백이 아닌 곳으로의 소켓 연결을 예외로 막는다.
  (루프백은 Windows의 asyncio 내부 socketpair가 쓰므로 허용한다.)
- google.genai.Client 생성을 실패시킨다.
"""
import ipaddress
import socket

import pytest


class NetworkBlockedError(AssertionError):
    pass


def _is_loopback(address) -> bool:
    try:
        host = address[0] if isinstance(address, (tuple, list)) else address
        if not isinstance(host, str):
            return False
        if host in ("localhost", ""):
            return True
        return ipaddress.ip_address(host).is_loopback
    except (ValueError, TypeError, IndexError):
        return False


def _install_guard(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("KAKAO_REST_API_KEY", raising=False)
    # 실행 셸의 오프라인 설정과 무관하게 기존 API는 Stub으로 검증한다.
    monkeypatch.delenv("DISABLE_EXTERNAL_AI", raising=False)
    # 새 서비스는 기본 Stub 모드로 검증한다. 실제 Gemini 모드는 테스트에서 쓰지 않는다.
    monkeypatch.delenv("AI_MODE", raising=False)

    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_create_connection = socket.create_connection

    def guarded_connect(self, address):
        if not _is_loopback(address):
            raise NetworkBlockedError(f"외부 네트워크 연결 시도가 차단되었습니다: {address!r}")
        return real_connect(self, address)

    def guarded_connect_ex(self, address):
        if not _is_loopback(address):
            raise NetworkBlockedError(f"외부 네트워크 연결 시도가 차단되었습니다: {address!r}")
        return real_connect_ex(self, address)

    def guarded_create_connection(address, *args, **kwargs):
        if not _is_loopback(address):
            raise NetworkBlockedError(f"외부 네트워크 연결 시도가 차단되었습니다: {address!r}")
        return real_create_connection(address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)

    try:
        from google import genai

        def blocked_client(*args, **kwargs):
            raise AssertionError("테스트에서 google.genai.Client를 만들 수 없습니다.")

        monkeypatch.setattr(genai, "Client", blocked_client)
    except ImportError:  # SDK가 없으면 막을 대상도 없다.
        pass


def pytest_configure(config):
    # 테스트 모듈 import(수집) 이전에도 SDK와 소켓을 차단한다.
    guard = pytest.MonkeyPatch()
    _install_guard(guard)
    config.add_cleanup(guard.undo)


@pytest.fixture(autouse=True)
def _offline_guard(monkeypatch):
    _install_guard(monkeypatch)
    from service.ai import gemini_core
    monkeypatch.setattr(gemini_core, "BUDGET", gemini_core.CallBudget())
    yield
