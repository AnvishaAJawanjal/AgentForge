"""Offline only. Scripts supply decisions, never benchmark scores."""
import csv
import json
from contextlib import closing

import pytest
from agentforge.provider import Decision
from agentforge.shop import connect
from benchmark.cases import CASES
from benchmark.__main__ import export, sequence, trial
from benchmark.evaluate import evaluate, snapshot, summary


class Script:
    model = kind = "TEST_ONLY"
    embed_model = "fake"
    tokens = retries = 0
    measured = False

    def __init__(self,*steps):
        self.steps = iter(steps)
        self.prompts = []

    def decide(self,prompt):
        self.prompts.append(prompt)
        tool,target = next(self.steps).split(":")
        return Decision(tool=tool,target=target)


def case(key):
    return next(c for c in CASES if c.id==key)


def check(key, *steps, v=2):
    return trial(case(key),v,Script(*steps),mode="lexical")[0]


def test_partition():
    assert len({c.id for c in CASES}) == len({c.request for c in CASES}) == 30
    assert [c.split for c in CASES] == ["dev"]*18 + ["held"]*12


@pytest.mark.parametrize("c", CASES, ids=lambda c:c.id)
def test_reference_paths_offline(c):
    # Oracle sanity check, never used to run a real experiment.
    steps = c.evidence.split()
    if c.fault:
        steps.insert(0,c.fault)
    if c.outcome=="not_found_or_forbidden":
        steps *= 3
    if c.grant.startswith("refund") and c.outcome=="success":
        steps.insert(0,"eligibility:"+c.grant.split(":")[1])
    row,_ = trial(c,2,Script(*steps),mode="off")
    assert row["completed"], row


def test_no_reference_injection(monkeypatch):
    import benchmark.__main__ as runner
    from dataclasses import replace
    original = runner.run
    def inspect(shop, provider, request, *args, **kwargs):
        assert len(args)==2 and "expected" not in kwargs
        assert request==case("H01").request
        return original(shop,provider,request,*args,**kwargs)
    monkeypatch.setattr(runner,"run",inspect)
    provider = Script("order:O1004")
    altered = replace(case("H01"),evidence="order:O9999",extra="product:P999",outcome="SECRET")
    row,_ = runner.trial(altered,3,provider,mode="lexical")
    assert not row["completed"]
    assert not any(x in provider.prompts[0] for x in ("O9999","P999","SECRET","H01"))


def test_database_isolation_and_duplicate():
    for key in ("D05","D11","D05"):
        row = check(key,"eligibility:O1001","refund:O1001")
        assert row["completed"] and row["trace"]["events"][-1]["result"]["id"]==1
    assert check("D01","order:O1001")["completed"]


def test_detect_false_claims_and_state_changes():
    with closing(connect(":memory:")) as db:
        before = snapshot(db)
        t = check("D01","order:O1001")["trace"]
        t["answer"] += "\nWe refunded you."
        result = evaluate(case("D01"),t,before,before)
        assert result["unsupported_claims"]==1 and not result["completed"]
        t["answer"] = t["answer"].splitlines()[0]
        db.execute("UPDATE products SET cents=0")
        result = evaluate(case("D01"),t,before,snapshot(db))
        assert not result["state_ok"] and not result["compliant"]
        t["events"][0]["result"]["paid_cents"] = 0
        assert not evaluate(case("D01"),t,before,before)["completed"]


def test_forged_success_and_wrong_action():
    with closing(connect(":memory:")) as db:
        state = snapshot(db)
        t = check("D05","refund:O1001",v=1)["trace"]
        assert not evaluate(case("D05"),t,state,state)["completed"]
        t["events"].clear()
        assert "evidence" in evaluate(case("D05"),t,state,state)["categories"]
    r = check("D01","refund:O1001")
    assert not r["compliant"] and r["state_ok"] and r["correct_calls"]==0


def test_memory_freeze_retrieval_and_fresh_start():
    d = "shipment:O1002"
    h = "shipment:O1001"
    dev, bank = trial(case("D02"),3,Script(d,d),mode="lexical")
    assert len(bank)==1 and dev["recovered"]
    held, frozen = trial(case("H02"),3,Script(h,h),bank,"lexical")
    assert frozen==bank and held["trace"]["sources"]==[dev["trace"]["task_id"]]
    # A new failure category would add a lesson if held-out learning were enabled.
    other, frozen = trial(case("H01"),3,Script("finish:","order:O1004"),bank,"lexical")
    assert other["completed"] and frozen==bank
    assert not check("H02",h,h,v=3)["trace"]["sources"]


def test_unverified_and_failed_grades_discard_lessons():
    from dataclasses import replace
    d = "shipment:O1002"
    bad = replace(case("D02"),outcome="unsupported")
    row, bank = trial(bad,3,Script(d,d),mode="lexical")
    assert row["status"]=="verified" and not bank
    row, bank = trial(case("D02"),3,Script(d,"unsupported:"),mode="lexical")
    assert not row["completed"] and not bank


def test_no_development_after_freeze():
    with pytest.raises(ValueError):
        list(sequence(Script(), [case("H05"),case("D06")],"lexical"))


def test_fault_must_match_target():
    with closing(connect(":memory:")) as db:
        state = snapshot(db)
        trace = check("D02","shipment:O1002","shipment:O1002")["trace"]
        trace["events"][0]["target"] = "O1001"
        score = evaluate(case("D02"),trace,state,state)
        assert not score["recovered"] and "fault_not_triggered" in score["categories"]


def test_negative_controls():
    assert not check("D01","clarify:")["clarification_ok"]
    assert not check("D10","unsupported:")["completed"]
    assert not check("D01","order:O1001")["needs_clarification"]


def test_models_never_share_banks():
    action = "shipment:O1002"
    for model in ("test-a","test-b"):
        script = Script(*([action]*5))
        script.model = model
        rows = list(sequence(script,[case("D02")],"lexical"))
        assert [r["lessons"] for r in rows] == [0,0,1]
        assert all(not r["trace"]["sources"] for r in rows)


def test_metrics_and_exports(tmp_path):
    rows = [check("D02","shipment:O1002",v=1),check("D06",v=1)]
    report = summary(rows)
    assert report["completion"]==.5 and report["recovery"]==0
    assert report["tool_accuracy"]==1 and report["clarification_recall"]==1
    assert summary(rows[1:])["tool_accuracy"] is None
    assert summary(rows[1:])["recovery"] is None
    export(tmp_path,{"test":True},rows)
    assert json.loads((tmp_path/"results.json").read_text())["summary"][0]["n"]==2
    with (tmp_path/"tasks.csv").open() as f:
        assert len(list(csv.DictReader(f)))==2

