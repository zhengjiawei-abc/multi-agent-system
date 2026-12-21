import asyncio
import re
from urllib.parse import parse_qs, urlsplit
from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import LLM
import server
from qflow_app.api import accounts, google_login, tasks
from qflow_app.connections import Connection, current_connection


@pytest.fixture
def workspace(tmp_path):
    app = FastAPI()
    store = server.SnapshotStore(tmp_path / "users.db")
    runtime = server.default_runtime()
    accounts.register(app, broadcast=AsyncMock(), store=store)
    tasks.register(app, broadcast=AsyncMock(), store=store, get_runtime=lambda: runtime,
                   runtime_snapshot=runtime.snapshot, schedule_auto_dispatch=Mock())
    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        yield client, runtime, store


def test_google(workspace, monkeypatch):
    client, _, store = workspace
    url = "/api/auth/google/"
    monkeypatch.delenv("QF_GOOGLE_CLIENT_ID", raising=False)
    assert client.post(url + "start").status_code == 503
    monkeypatch.setenv("QF_GOOGLE_CLIENT_ID", "fixture")
    monkeypatch.setenv("QF_GOOGLE_CLIENT_SECRET", "private-fixture")
    local = store.create_user("someone", "someone", "!")
    for valid in (False, True, True):
        data = client.post(url + "start").json()
        assert "private-fixture" not in str(data)
        params = parse_qs(urlsplit(data["url"]).query)
        assert params["code_challenge_method"] == ["S256"]
        args = {"state": params["state"][0], "code": "test"}
        claims = {"sub": "someone", "nonce": params["nonce"][0] if valid else "bad"}
        with patch.object(google_login, "verify", return_value=claims), \
                patch("httpx.AsyncClient.post", new=AsyncMock(return_value=Mock(
                    json=lambda: {"id_token": "test"}))):
            page = client.get(url + "callback", params=args)
        assert client.get(url + "callback", params=args).status_code == 400
        if not valid:
            assert page.status_code == 401
            continue
        pin = re.search("<code>(.*?)</code>", page.text)[1]
        body = {"pin": pin, "ticket": data["ticket"]}
        user = client.post(url + "finish", json=body).json()["user"]
        assert user["id"] != local["id"] and user["id"] == store.google_user("someone")["id"]
        assert user["role"] == "Developer" and "password_hash" not in user
        assert client.post(url + "finish", json=body).status_code == 401
    with patch.object(google_login, "time", monotonic=lambda: 0):
        data = client.post(url + "start").json()
    state = parse_qs(urlsplit(data["url"]).query)["state"][0]
    assert client.get(url + "callback", params={"state": state, "code": "test"}).status_code == 400


def test_connection_is_task_scoped(workspace, monkeypatch):
    client, runtime, store = workspace
    user = store.create_user("owner", "owner", "!")
    store.create_session("example", user["id"], "2099-01-01T00:00:00")
    headers = {"Authorization": "Bearer example"}
    config = dict(url="https://example.invalid/v1", key="fixture-only", model="demo")
    body = {"title": "code", "connection": config}
    assert client.post("/api/tasks", json=body).status_code == 401
    jobs = []
    for model in ("first", "second"):
        config["model"] = model
        res = client.post("/api/tasks", json=body, headers=headers)
        assert res.status_code == 200 and "fixture-only" not in res.text and ".invalid" not in res.text
        jobs.append(runtime.tasks[res.json()["created_task_id"]])

    async def work(task):
        await asyncio.sleep(0)
        result = await asyncio.to_thread(LLM.invoke_agent, "frontend", "test")
        assert result == task.connection.model

    def complete(url, **kwargs):
        assert url == config["url"] + "/chat/completions"
        assert kwargs["headers"]["Authorization"] == "Bearer fixture-only"
        assert not kwargs["follow_redirects"]
        choice = {"finish_reason": "stop", "message": {"content": kwargs["json"]["model"]}}
        return Mock(json=lambda: {"choices": [choice]})

    async def run():
        await asyncio.gather(*(server.execute_task(t) for t in jobs))

    monkeypatch.setattr(server, "_run_task", work)
    with patch("httpx.post", side_effect=complete):
        asyncio.run(run())
    assert not current_connection.get() and not any(t.connection for t in jobs)
    with patch("httpx.post", side_effect=Exception(config["key"])):
        with pytest.raises(RuntimeError) as err:
            Connection.parse(config).complete("test")
        assert config["key"] not in str(err.value)


@pytest.mark.parametrize("url", ["http://example.invalid", "https://x@y", "https://x?k=y", "https://x#y"])
def test_reject_invalid_endpoint(url):
    with pytest.raises(ValueError):
        Connection.parse(dict(url=url, model="model", key="fixture"))


def test_temporary_access(workspace):
    client, _, _ = workspace
    route = dict(url="https://example.invalid/v1", model="demo", key="never-save")
    with patch.object(Connection, "complete", side_effect=RuntimeError):
        assert client.post("/api/auth/key", json=route).status_code == 401
    with patch.object(Connection, "complete", return_value="OK"):
        login = client.post("/api/auth/key", json=route).json()
    assert login["user"]["temporary"] and "never-save" not in str(login)
    auth = {"Authorization": "Bearer " + login["token"]}
    assert client.get("/api/auth/me", headers=auth).status_code == 401
    job = {"title": "code"}
    assert client.post("/api/tasks", json=job, headers=auth).status_code == 403
    job["connection"] = route
    assert client.post("/api/tasks", json=job, headers=auth).status_code == 200
    client.post("/api/auth/key/logout", headers=auth)
    assert client.post("/api/tasks", json=job, headers=auth).status_code == 401
