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
