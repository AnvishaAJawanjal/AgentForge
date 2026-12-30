import json
import httpx

from compare import compare
from agentforge.provider import Live, Decision


def test_fresh_trials():
    class Script:
        model = kind = "TEST_ONLY"
        tokens = retries = 0
        measured = False

        def decide(self, prompt):
            if "Track shipment" in prompt:
                return Decision(tool="shipment",target="O1002")
            tool = "eligibility" if "whether the item" in prompt else "refund"
            return Decision(tool=tool,target="O1001")

    rows = list(compare(Script(), "off"))
    assert len(rows) == 6
    assert all(r["passed"] for r in rows)


def test_compatible_api(monkeypatch):
    monkeypatch.setenv("AF_PROVIDER","openai")
    monkeypatch.setenv("AF_URL","http://localhost/v1")
    provider = Live("test", remote=True)
    provider.client.close()

    def respond(req):
        if req.url.path == "/v1/models":
            return httpx.Response(200,json={"data":[{"id":"test"}]})
        assert req.url.path == "/v1/chat/completions"
        assert json.loads(req.content)["response_format"]["type"] == "json_object"
        msg = {"content":json.dumps({"tool":"order","target":"O1001"})}
        return httpx.Response(200,json={"choices":[{"message":msg}],"usage":{"total_tokens":42}})

    provider.client = httpx.Client(base_url="http://localhost/v1/", transport=httpx.MockTransport(respond))
    with provider.client:
        assert provider.check() == ["listed"]
        assert provider.decide("JSON").tool == "order"
        assert provider.tokens == 42

