import io
import json
import urllib.error

from app.providers import openai_compatible as oc


class _Resp:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_text_only_system_message_and_retry_on_tool_call_400(monkeypatch):
    sent = []

    def fake_urlopen(request, timeout=0):
        payload = json.loads(request.data.decode())
        sent.append(payload)
        if len(sent) == 1:
            body = b'{"error":{"message":"Tool choice is none, but model called a tool","code":"tool_use_failed"}}'
            raise urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(body))
        return _Resp(json.dumps({"choices": [{"message": {"content": "fine"}}]}).encode())

    monkeypatch.setattr(oc.urllib.request, "urlopen", fake_urlopen)
    prov = oc.OpenAICompatibleProvider("p", "http://x/v1", "k", ["m"])
    out = prov._generate_sync("m", "hello")
    assert out["response"] == "fine" and len(sent) == 2
    assert sent[0]["messages"][0]["role"] == "system" and sent[0]["messages"][1]["content"] == "hello"
    assert "plain text only" in sent[1]["messages"][1]["content"]


def test_other_http_errors_are_not_retried(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout=0):
        calls.append(1)
        raise urllib.error.HTTPError("u", 429, "Too Many", {}, io.BytesIO(b"rate limit"))

    monkeypatch.setattr(oc.urllib.request, "urlopen", fake_urlopen)
    prov = oc.OpenAICompatibleProvider("p", "http://x/v1", "k", ["m"])
    try:
        prov._generate_sync("m", "hello")
        assert False, "should raise"
    except RuntimeError as exc:
        assert "429" in str(exc) and len(calls) == 1
