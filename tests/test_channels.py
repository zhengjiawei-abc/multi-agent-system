import json
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import connector_sender
import server
from qflow_app.api import integrations


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    app = FastAPI()
    store = server.SnapshotStore(tmp_path / "sample.db")
    monkeypatch.setattr(server, "store", store)
    monkeypatch.setattr(connector_sender, "CONNECTOR_CONFIG_PATH", tmp_path / "connector.config.json")
    for channel in ("FEISHU", "WECOM"):
        monkeypatch.delenv(channel + "_WEBHOOK_URL", raising=False)
    transport = Mock()
    monkeypatch.setattr(connector_sender, "HTTPSConnection", transport)
    integrations.register(app, create_inbound_task=Mock(), handle_feishu_bot_message=server.handle_feishu_bot_message,
                          runtime_snapshot=lambda: {}, store=store)
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 5000)) as client:
        yield client, transport, store


def test_not_configured_is_not_a_delivery(workspace):
    client, transport, store = workspace
    url = "/api/connectors/"
    assert not client.get(url + "config").json()["feishu_configured"]
    assert client.post(url + "send-feishu", json={"text":"sample"}).status_code == 409
    assert client.post(url + "test-wecom").status_code == 409
    assert client.post(url + "config", json={"feishu_webhook_url":"https://example.invalid"}).status_code == 400
    assert client.post(url + "config", json={}, headers={"Origin":"https://example.invalid"}).status_code == 403
    assert not store.recent_outbox()
    transport.assert_not_called()


@pytest.mark.parametrize("channel,base,key", [
    ("feishu","https://open.feishu.cn/open-apis/bot/v2/hook/","code"),
    ("wecom","https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=","errcode"),
])
def test_delivery_uses_platform_confirmation(workspace, channel, base, key):
    client, transport, store = workspace
    url = "/api/connectors/"
    config = client.post(url + "config", json={channel+"_webhook_url":base+"example-only"})
    assert config.json()[channel+"_configured"] and "example-only" not in config.text
    response = transport.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = json.dumps({key:0}).encode()
    assert client.post(url+"test-"+channel).json()["status"] == "sent"
    data = json.loads(transport.return_value.request.call_args.args[2])
    assert ("msg_type" if channel == "feishu" else "msgtype") in data
    for raw in [json.dumps({key:123}).encode(), b"{}", b"<html>"]:
        response.read.return_value = raw
        item = client.post(url+"send-"+channel, json={"text":"sample"}).json()
        assert item["status"] == "failed" and item["sent_at"] is None
    transport.return_value.request.side_effect = OSError("example-only")
    result = client.post(url+"test-"+channel)
    assert result.json()["status"] == "failed" and "example-only" not in result.text


def test_local_bot_does_not_post_to_group(workspace, monkeypatch):
    client, transport, store = workspace
    monkeypatch.setenv("FEISHU_WEBHOOK_URL", "https://open.feishu.cn/open-apis/bot/v2/hook/example-only")
    assert client.get("/api/connectors/config").json()["feishu_configured"]
    assert client.post("/api/bot/chat", json={"text":"/help"}).json()["reply"]["status"] == "local"
    transport.assert_not_called()
    assert not store.recent_outbox()
    assert not server.should_sync_project_file(server.ROOT / "connector.config.json")
