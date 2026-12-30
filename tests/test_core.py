import json
import sqlite3
import httpx
import pytest

from agentforge.engine import run
from agentforge.memory import Memory
from agentforge.provider import Decision, Live, Unavailable
from agentforge.shop import connect, Shop


class Mock:
    kind = "TEST_ONLY"
    model = "script"
    embed_model = "test-vector"
    retries = tokens = 0
    measured = False

    def __init__(self, *steps):
        self.steps = iter(steps)
        self.prompts = []

    def decide(self, prompt):
        self.prompts.append(prompt)
        step = next(self.steps)
        if step == "invalid":
            raise ValueError()
        return Decision(tool=step[0], target=step[1])

    def embed(self, text):
        return [1., 0.] if text == "shipment" else [0., 1.]


@pytest.fixture
def shop(tmp_path):
    db = connect(tmp_path / "test.db")
    yield Shop(db, "C1", [(t, f"O100{i}") for t in ("refund","ticket") for i in range(1,6)])
    db.close()


track = ("shipment", "O1001")
query = "Track O1001"
eligible = ("eligibility", "O1001")
refund = ("refund", "O1001")


@pytest.mark.parametrize("v",[1,2,3])
def test_success(shop,v):
    r = run(shop, Mock(track), query, v)
    assert r["status"] == ("completed" if v == 1 else "verified")
    assert r["events"][0]["result"]["status"] == "delivered"


@pytest.mark.parametrize("q,status",[("Track shipment","clarify"),("dance","unsupported"),
                                     ("Cancel order O1001","unsupported")])
def test_missing(shop,q,status):
    assert run(shop, Mock(), q)["status"] == status


@pytest.mark.parametrize("id",["O1003","O9999"])
def test_private(shop,id):
    r = run(shop, Mock(("order",id)), "Order status "+id, retries=0)
    assert r["failures"] == ["not_found_or_forbidden"]


def test_invalid(shop):
    with pytest.raises(ValueError):
        shop.execute(Decision(tool="order", target="' OR 1=1"))
    with pytest.raises(ValueError):
        Decision(tool="shell", target="dir")
    r = run(shop, Mock("invalid","invalid","invalid"), query)
    assert r["status"] == "failed" and r["retries"] == 2


def test_budget(shop):
    r = run(shop, Mock(("order","O1001")), query, budget=1)
    assert r["status"] == "budget_exhausted"


def test_authorization(shop):
    for k in ("O1002","O1003","O1004","O1005"):
        with pytest.raises((PermissionError, LookupError)):
            shop.execute(Decision(tool="refund",target=k))
    assert run(shop, Mock(refund), query)["status"] == "denied"
    assert run(Shop(shop.db,"C1"), Mock(refund), "Request refund O1001")["status"] == "denied"
    assert not shop.db.execute("SELECT * FROM refunds").fetchall()


@pytest.mark.parametrize("v",[1,2,3])
def test_idempotent(shop,v):
    for _ in range(2):
        steps = [eligible,refund] if v > 1 else [refund]
        r = run(shop, Mock(*steps), "Request refund O1001", v)
        assert r["status"] in ("verified","completed")
    assert len(shop.db.execute("SELECT * FROM refunds").fetchall()) == 1


def test_multi(shop):
    r = run(shop, Mock(track,("ticket","O1001")), "Track O1001 and open a ticket")
    assert len(r["checks"]) == 2 and r["status"] == "verified"


@pytest.mark.parametrize("step,q",[(("product","P101"),"Show product P101"),
                                    (("policy","refund"),"Refund policy")])
def test_public(shop,step,q):
    assert run(shop, Mock(step), q)["status"] == "verified"


def test_transient(shop,monkeypatch):
    execute = shop.execute
    def fail_once(*args,**kwargs):
        monkeypatch.setattr(shop, "execute", execute)
        raise sqlite3.OperationalError("sensitive")
    monkeypatch.setattr(shop, "execute", fail_once)
    r = run(shop, Mock(track,track), query+" secret=abc")
    assert r["status"] == "verified" and r["retries"] == 1
    assert "sensitive" not in json.dumps(r) and "secret" not in json.dumps(r)


def test_false_success(shop,monkeypatch):
    execute = shop.execute
    def fake(d,inspect=False):
        if d.tool == "refund" and not inspect:
            return {"status":"pending"}
        return execute(d,inspect)
    monkeypatch.setattr(shop,"execute",fake)
    r = run(shop, Mock(eligible,refund), "Request refund O1001", retries=0)
    assert r["status"] == "failed" and not r["checks"][-1]["passed"]
    assert not shop.db.execute("SELECT * FROM lessons").fetchall()


@pytest.mark.parametrize("mode",["lexical","semantic"])
def test_lessons(shop,tmp_path,mode):
    for _ in range(2):
        run(shop, Mock(("finish",""),track), query, memory=mode)
    db = connect(tmp_path / "test.db")
    try:
        assert len(db.execute("SELECT * FROM lessons").fetchall()) == 1
        m = Mock(track)
        assert run(Shop(db,"C1"),m,query,memory=mode)["sources"]
        assert "fresh evidence" in m.prompts[0]
        assert not Memory(db,"C2",mode,m).retrieve("shipment")
        assert not Memory(db,"C1",mode,m).retrieve("product")
        assert not run(shop,Mock(track),query,memory="off")["sources"]
        Memory(db,"C1",mode,m).reset()
        assert not Memory(db,"C1",mode,m).retrieve("shipment")
    finally:
        db.close()


def test_offline(shop,monkeypatch):
    monkeypatch.setenv("AF_RETRIES","1")
    llm = Live()
    llm.client.close()
    def down(req):
        raise httpx.ConnectError("secret")
    llm.client = httpx.Client(transport=httpx.MockTransport(down),base_url="http://localhost")
    with llm.client:
        r = run(shop,llm,query,2)
        assert r["status"] == "provider_unavailable" and r["provider_retries"] == 1


def test_api_opt_in(monkeypatch):
    monkeypatch.setenv("AF_PROVIDER","openai")
    with pytest.raises(ValueError):
        Live()

