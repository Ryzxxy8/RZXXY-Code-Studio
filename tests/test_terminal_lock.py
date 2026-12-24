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
