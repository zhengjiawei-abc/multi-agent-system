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


def test_available_methods_do_not_expose_provider_config(workspace, monkeypatch):
    client, _, _ = workspace
    monkeypatch.delenv("QF_GOOGLE_CLIENT_SECRET", raising=False)
    assert client.get("/api/auth/methods").json() == {"local": True, "google": False, "key": True}
    monkeypatch.setenv("QF_GOOGLE_CLIENT_ID", "fixture")
    monkeypatch.setenv("QF_GOOGLE_CLIENT_SECRET", "fixture")
    assert client.get("/api/auth/methods").json() == {"local": True, "google": True, "key": True}
    with TestClient(client.app, client=("192.0.2.1", 50001)) as remote:
        assert remote.get("/api/auth/methods").json()["key"] is False


@pytest.fixture
def sms(monkeypatch):
    for key in ["ALIBABA_CLOUD_ACCESS_KEY_ID", "ALIBABA_CLOUD_ACCESS_KEY_SECRET",
                "QF_SMS_SIGN_NAME", "QF_SMS_TEMPLATE_CODE"]:
        monkeypatch.setenv(key, "fixture")
    with patch("alibabacloud_dysmsapi20170525.client.Client.send_sms_with_options") as send:
        send.return_value = Mock(status_code=200, body=Mock(code="OK"))
        yield send


def test_sms_registration_and_reset(workspace, sms):
    import json
    client, _, store = workspace
    target = "13000000000"
    url = "/api/auth/request-code"
    sent = client.post(url, json={"target": target})
    assert sent.status_code == 200 and "dev_code" not in sent.json()
    request = sms.call_args.args[0]
    assert request.phone_numbers == target
    code = json.loads(request.template_param)["code"]
    assert code not in sent.text and target not in sent.text
    assert client.post(url, json={"target": target}).status_code == 429
    assert sms.call_count == 1
    payload = dict(phone=target, username="example", password="sample-123", code=code)
    assert client.post("/api/auth/register", json=payload).status_code == 200
    assert client.post("/api/auth/register", json=payload).status_code == 400
    with store._connect() as conn:
        conn.execute("UPDATE verification_code SET created_at='2000-01-01'")
    assert client.post(url, json={"target":target,"purpose":"reset_password"}).status_code == 200
    reset = json.loads(sms.call_args.args[0].template_param)["code"]
    data = dict(target=target, new_password="new-sample-123", code=reset)
    assert client.post("/api/auth/reset-password",json=data).status_code == 200
    assert client.post("/api/auth/reset-password",json=data).status_code == 400
    assert client.post("/api/auth/login",json=dict(account=target,password=data["new_password"])).status_code==200


def test_no_development_code(workspace, monkeypatch):
    client, _, _ = workspace
    monkeypatch.delenv("QF_SMS_SIGN_NAME", raising=False)
    monkeypatch.delenv("QF_SMTP_HOST", raising=False)
    for target in ["13000000000","example@example.org"]:
        res = client.post("/api/auth/send-code",json={"target":target})
        assert res.status_code == 503 and "dev_code" not in res.text


def test_provider_rejection_never_activates_code(workspace, sms):
    client, _, store = workspace
    sms.return_value.body.code = "REJECTED"
    res = client.post("/api/auth/send-code",json={"target":"13000000000"})
    assert res.status_code == 502 and "REJECTED" not in res.text
    with store._connect() as conn:
        assert conn.execute("SELECT code_hash FROM verification_code").fetchone()[0] == ""


def test_sms_attempt_limit_and_purpose(workspace, sms):
    import json
    client, _, _ = workspace
    payload = dict(target="13000000000")
    assert client.post("/api/auth/request-code",json=payload).status_code == 200
    code = json.loads(sms.call_args.args[0].template_param)["code"]
    assert client.post("/api/auth/reset-password",json={**payload,"code":code,"new_password":"sample-pass"}).status_code==400
    body = dict(username="demo",phone=payload["target"],password="sample-pass")
    for value in ["000000"]*5 + [code]:
        assert client.post("/api/auth/register",json={**body,"code":value}).status_code == 400
