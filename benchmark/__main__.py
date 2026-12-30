import argparse
import csv
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path

from agentforge.engine import run
from agentforge.memory import Memory
from agentforge.provider import Live
from agentforge.shop import Shop, connect
from .cases import CASES, PILOT
from .evaluate import evaluate, snapshot, summary

MODELS = ("qwen2.5-coder:3b","qwen2.5-coder:1.5b")
LIMITS = dict(budget=6, retries=2)


class Store(Shop):
    def __init__(self, db, case):
        grants = [tuple(case.grant.split(":"))] if case.grant else []
        super().__init__(db, case.customer, grants)
        self.fault = case.fault
        if case.initial:
            name, target = case.initial.split(":")
            sql = {"refund":"INSERT INTO refunds VALUES (1,?,'pending')",
                   "ticket":"INSERT INTO tickets VALUES (1,?,'open')"}[name]
            with db:
                db.execute(sql, (target,))

    def execute(self, decision, inspect=False):
        if not inspect and self.fault == decision.tool + ":" + decision.target:
            self.fault = ""
            raise sqlite3.OperationalError("injected transient fault")
        return super().execute(decision, inspect)


def trial(case, version, provider, bank=(), mode="semantic"):
    with closing(connect(":memory:")) as db:
        store = Store(db,case)
        before = snapshot(db)
        adaptive = version == 3 and mode != "off"
        if adaptive:
            Memory(db, store.customer, mode, provider)
            with db:
                db.executemany("INSERT INTO lessons VALUES (?,?,?,?,?,?,?,?,?,?)", bank)
        trace = run(store, provider, case.request, version, mode, **LIMITS, learn=case.split=="dev")
        after = snapshot(db)
        scores = evaluate(case, trace, before, after)
        if adaptive:
            current = tuple(tuple(row) for row in db.execute("SELECT * FROM lessons ORDER BY rowid"))
            if case.split == "held" and current != bank:
                raise RuntimeError("Frozen memory changed")
            if case.split == "dev" and scores["completed"] and trace["status"]=="verified":
                bank = current
        row = dict(model=provider.model, version=version, split=case.split, case=case.id,
                   status=trace["status"], **scores, lessons=len(bank), trace=trace)
        return row, bank


def sequence(provider, cases, mode):
    for version in (1,2,3):
        bank = ()
        held = False
        for case in cases:
            if held and case.split != "held":
                raise ValueError("Development must precede evaluation")
            held |= case.split == "held"
            row, bank = trial(case,version,provider,bank,mode)
            yield row


def export(path, config, rows):
    key = lambda r: (r["model"],r["version"],r["split"])
    groups = [dict(model=m,version=v,split=s,**summary(list(g)))
              for (m,v,s),g in groupby(sorted(rows,key=key),key)]
    report = dict(config=config, results=rows, summary=groups)
    temp = path/"results.tmp"
    temp.write_text(json.dumps(report,indent=2), encoding="utf8")
    temp.replace(path/"results.json")
    for name, records in [("tasks",rows),("summary",groups)]:
        with (path/(name+".csv")).open("w",newline="",encoding="utf8") as f:
            writer = csv.DictWriter(f, fieldnames=records[0].keys())
            writer.writeheader()
            for record in records:
                writer.writerow({k:json.dumps(v) if isinstance(v,(list,dict)) else v for k,v in record.items()})


def main():
    p = argparse.ArgumentParser(description="Sequential local-only AgentForge evaluation")
    p.add_argument("--suite",choices=("pilot","dev","full"),default="pilot")
    p.add_argument("--model",choices=(*MODELS,"both"),default=MODELS[0])
    p.add_argument("--memory",choices=("semantic","lexical","off"),default="semantic")
    a = p.parse_args()
    cases = [c for c in CASES if a.suite=="full" or (c.split=="dev" if a.suite=="dev" else c.id in PILOT)]
    models = MODELS if a.model=="both" else [a.model]
    os.environ.update(AF_PROVIDER="ollama",AF_URL="http://127.0.0.1:11434",
                      AF_EMBED_MODEL="all-minilm:latest",AF_RETRIES="1",AF_TIMEOUT="120")
    path = Path("data/experiments")/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path.mkdir(parents=True)
    config = dict(**vars(a), models=models, cases=[c.id for c in cases], provider="ollama",
                  embedding="all-minilm:latest", temperature=0, context=2048, prediction_limit=100,
                  timeout=120, transport_retries=1, **LIMITS, id=path.name,
                  dataset_sha256=hashlib.sha256(json.dumps([asdict(c) for c in CASES]).encode()).hexdigest())
    print(path,flush=True)
    rows = []
    for model in models:
        provider = Live(model)
        with provider.client:
            provider.check()
            for row in sequence(provider,cases,a.memory):
                rows.append(row)
                export(path,config,rows)
                print(model,row["version"],row["case"],row["status"],row["completed"],
                      row["elapsed_ms"],flush=True)
                if row["status"]=="provider_unavailable":
                    raise SystemExit("Local provider unavailable. Partial results saved.")


if __name__ == "__main__":
    main()

