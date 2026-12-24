import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from app.terminal import router
from app.security import current_user

app=FastAPI()
app.include_router(router)
app.dependency_overrides[current_user]=lambda:{"id":1}
client=TestClient(app)

def test_capabilities_locked():
    assert client.get("/api/terminal/capabilities").json()=={"interactive":False,"package_install":False}

def test_socket_locked():
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/terminal/ws"):
            pass

def test_package_locked():
    assert client.post("/api/terminal/packages",json={"name":"numpy","version":"2.1.0"}).status_code==503

@pytest.mark.parametrize("name",["--index-url","https://example.org/x","a;echo","../x"])
def test_package_input_rejected(name):
    assert client.post("/api/terminal/packages",json={"name":name,"version":"2.1.0"}).status_code==422


@pytest.mark.parametrize("origin", [None, "null", "https://evil.example",
                                    "https://studio.example.invalid.evil.example"])
def test_untrusted_origin_denied_before_auth(monkeypatch, origin):
    from app import terminal
    monkeypatch.setattr(terminal.settings, "public_origin", "https://studio.example.invalid")
    def unexpected_auth(socket):
        pytest.fail("Untrusted origin reached authentication")
    monkeypatch.setattr(terminal, "current_user", unexpected_auth)
    headers = {} if origin is None else {"origin": origin}
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/api/terminal/ws", headers=headers):
            pytest.fail("Socket accepted")
    assert exc.value.code == 1008


@pytest.mark.parametrize("authenticated", [False, True])
def test_trusted_origin_checks_session_but_stays_locked(monkeypatch, authenticated):
    from app import terminal
    from fastapi import HTTPException
    monkeypatch.setattr(terminal.settings, "public_origin", "https://studio.example.invalid")
    calls = []
    def authenticate(socket):
        calls.append(True)
        if not authenticated:
            raise HTTPException(401, "Please sign in")
        return {"id": 1}
    monkeypatch.setattr(terminal, "current_user", authenticate)
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/api/terminal/ws", headers={
            "origin": "https://studio.example.invalid"
        }):
            pytest.fail("Socket accepted")
    assert exc.value.code == 1008
    assert calls == [True]


def test_unconfigured_origin_fails_closed(monkeypatch):
    from app import terminal
    monkeypatch.setattr(terminal.settings, "public_origin", "")
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/api/terminal/ws", headers={
            "origin": "https://studio.example.invalid"
        }):
            pytest.fail("Socket accepted")
    assert exc.value.code == 1008


@pytest.mark.parametrize("origins", [
    ["https://studio.example.invalid", "https://studio.example.invalid"],
    ["https://studio.example.invalid", "https://other.example.invalid"],
    ["https://other.example.invalid", "https://studio.example.invalid"],
])
def test_duplicate_origin_headers_denied_before_auth(monkeypatch, origins):
    from app import terminal
    monkeypatch.setattr(terminal.settings, "public_origin", "https://studio.example.invalid")
    def unexpected_auth(socket):
        pytest.fail("Duplicate origins reached authentication")
    monkeypatch.setattr(terminal, "current_user", unexpected_auth)
    import asyncio

    messages = []
    scope = {
        "type": "websocket",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "scheme": "wss",
        "path": "/api/terminal/ws",
        "raw_path": b"/api/terminal/ws",
        "root_path": "",
        "query_string": b"",
        "headers": [(b"origin", origin.encode("ascii")) for origin in origins],
        "client": ("127.0.0.1", 12345),
        "server": ("studio.example.invalid", 443),
        "subprotocols": [],
    }

    async def receive():
        return {"type": "websocket.connect"}

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    assert len(messages) == 1
    assert messages[0]["type"] == "websocket.close"
    assert messages[0]["code"] == 1008


@pytest.mark.parametrize("configured", [
    "ftp://studio.example.invalid", "https://", "https://studio.example.invalid/",
    "https://studio.example.invalid/path", "https://studio.example.invalid?q=dummy",
    "https://studio.example.invalid#dummy", "https://dummy@studio.example.invalid",
    "https://studio.example.invalid:0", "https://studio.example.invalid:invalid",
    "https://studio.example.invalid:65536", "https://[invalid",
])
def test_invalid_configured_origin_denied_before_auth(monkeypatch, configured):
    from app import terminal
    monkeypatch.setattr(terminal.settings, "public_origin", configured)
    def unexpected_auth(socket):
        pytest.fail("Invalid configured origin reached authentication")
    monkeypatch.setattr(terminal, "current_user", unexpected_auth)
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/api/terminal/ws", headers={"origin": configured}):
            pytest.fail("Socket accepted")
    assert exc.value.code == 1008


@pytest.mark.parametrize("cookie", [None, "dummy-invalid-session"])
def test_missing_or_invalid_real_session_cookie(monkeypatch, tmp_path, cookie):
    from app import terminal
    from app.db import init_db
    monkeypatch.setattr(terminal.settings, "database_path", str(tmp_path / "dummy.sqlite"))
    monkeypatch.setattr(terminal.settings, "public_origin", "https://studio.example.invalid")
    init_db()
    application = FastAPI()
    application.include_router(router)
    with TestClient(application, base_url="https://studio.example.invalid") as real_client:
        if cookie is not None:
            real_client.cookies.set("rzxxy_session", cookie)
        calls = []
        def observed_auth(socket):
            calls.append(True)
            return current_user(socket)
        monkeypatch.setattr(terminal, "current_user", observed_auth)
        with pytest.raises(WebSocketDisconnect) as exc:
            with real_client.websocket_connect("/api/terminal/ws", headers={
                "origin": "https://studio.example.invalid"
            }):
                pytest.fail("Socket accepted")
        assert exc.value.code == 1008
        assert calls == [True]
        assert real_client.get("/api/terminal/capabilities").status_code == 401
        assert real_client.post("/api/terminal/packages", json={
            "name": "dummy-package", "version": "1.0"
        }).status_code == 401


@pytest.mark.parametrize("scheme, expected_calls", [("http", 0), ("https", 1)])
def test_production_requires_https_origin_and_keeps_execution_locked(
        monkeypatch, scheme, expected_calls):
    from app import terminal
    origin = f"{scheme}://studio.example.invalid"
    monkeypatch.setattr(terminal.settings, "production", True)
    monkeypatch.setattr(terminal.settings, "public_origin", origin)
    calls = []
    def authenticate(socket):
        calls.append(True)
        return {"id": 1}
    monkeypatch.setattr(terminal, "current_user", authenticate)
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/api/terminal/ws", headers={"origin": origin}):
            pytest.fail("Socket accepted")
    assert exc.value.code == 1008
    assert len(calls) == expected_calls
