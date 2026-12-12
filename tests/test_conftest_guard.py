import os
import socket

import pytest


def test_api_key_is_removed(monkeypatch):
    # conftest의 autouse fixture가 이미 키를 지운 상태여야 한다.
    assert os.environ.get("GEMINI_API_KEY") is None


def test_external_socket_connect_is_blocked():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(AssertionError):
            s.connect(("93.184.216.34", 80))
    finally:
        s.close()


def test_create_connection_to_external_host_is_blocked():
    with pytest.raises(AssertionError):
        socket.create_connection(("example.com", 80), timeout=1)


def test_genai_client_creation_fails():
    from google import genai

    with pytest.raises(AssertionError):
        genai.Client(api_key="dummy")


def test_scripts_directory_is_not_collected():
    import configparser
    from pathlib import Path

    cfg = configparser.ConfigParser()
    cfg.read(Path(__file__).resolve().parent.parent / "pytest.ini", encoding="utf-8")
    assert cfg["pytest"]["testpaths"].strip() == "tests"
    assert "scripts" in cfg["pytest"]["norecursedirs"]