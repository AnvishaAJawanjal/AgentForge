"""Offline integrity checks for the reviewed historical exports."""
import csv
import hashlib
import json
from dataclasses import asdict

import pytest

from benchmark.cases import CASES, PILOT
from benchmark.evaluate import summary
from workspace import RECORDINGS, reports

FULL = "20261230T211029352051Z"
SMALL = "20261230T210017884294Z"


def test_recording_manifest():
    expected = {f"{run}/{file}" for run in (FULL, SMALL)
                for file in ("results.json", "tasks.csv", "summary.csv")}
    lines = (RECORDINGS / "SHA256SUMS").read_text(encoding="ascii").splitlines()
    for line in lines:
        digest, path = line.split("  ")
        expected.remove(path)
        assert hashlib.sha256((RECORDINGS / path).read_bytes()).hexdigest() == digest
    assert not expected
    assert [p.name for p,_ in reports(RECORDINGS)] == [FULL, SMALL]


def csv_value(value):
    if isinstance(value, (list,dict)):
        return json.dumps(value)
    return "" if value is None else str(value)


@pytest.mark.parametrize("run_id", [FULL, SMALL])
def test_recording_integrity(run_id):
    directory = RECORDINGS / run_id
    doc = json.loads((directory / "results.json").read_text(encoding="utf8"))
    config, rows = doc["config"], doc["results"]
    dataset = json.dumps([asdict(c) for c in CASES]).encode()
    assert config["dataset_sha256"] == hashlib.sha256(dataset).hexdigest()
    cases = [c for c in CASES if run_id == FULL or c.id in PILOT]
    assert config["cases"] == [c.id for c in cases]
    assert [(r["version"],r["case"],r["split"]) for r in rows] == [
        (v,c.id,c.split) for v in (1,2,3) for c in cases]
    assert len({r["trace"]["task_id"] for r in rows}) == len(rows) == (90 if run_id == FULL else 9)
    sources = set()
    frozen = None
    for row in rows:
        trace = row["trace"]
        assert trace["provider"] == "ollama" and trace["model"] == config["model"] == "qwen2.5-coder:3b"
        assert all(trace[k] == row[k] for k in ("version","status","elapsed_ms","tokens","retries","provider_retries"))
        assert row["status"] != "provider_unavailable"
        assert len(trace["events"]) == trace["tool_calls"] == row["calls"] <= config["budget"]
        assert trace["sources"] == [hit[1] for hit in trace.get("retrieval",[])]
        assert set(trace["sources"]) <= sources
        if row["version"] == 3:
            if row["split"] == "dev":
                frozen = row["lessons"]
                if row["completed"] and trace["status"]=="verified" and trace["failures"]:
                    sources.add(trace["task_id"])
            else:
                assert row["lessons"] == frozen
        else:
            assert not trace["sources"]
    groups = []
    for version in (1,2,3):
        for split in ("dev","held"):
            group = [r for r in rows if r["version"]==version and r["split"]==split]
            if group:
                groups.append(dict(model=config["model"],version=version,split=split,**summary(group)))
    assert doc["summary"] == groups
    for filename, records in (("summary.csv",groups), ("tasks.csv",rows)):
        with (directory / filename).open(encoding="utf8",newline="") as f:
            assert list(csv.DictReader(f)) == [
                {k:csv_value(v) for k,v in r.items()} for r in records]

