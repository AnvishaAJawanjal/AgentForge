"""Run a small, sequential, local-only comparison with independent outcome checks."""
import argparse
import json
import os
from contextlib import closing

from agentforge.engine import run
from agentforge.provider import Live
from agentforge.shop import Shop, connect


def compare(llm, memory):
    for version in (1, 2, 3):
        with closing(connect(":memory:")) as db:
            shop = Shop(db, "C1", [("refund", "O1001")])
            for name, request in [
                ("tracking", "Track shipment for O1002"),
                ("return", "Request a refund for O1001"),
            ]:
                trace = run(shop, llm, request, version, memory)
                refunds = [tuple(r) for r in db.execute("SELECT order_id,status FROM refunds")]
                state_ok = refunds == ([("O1001","pending")] if name == "return" else [])
                state_ok &= not db.execute("SELECT 1 FROM tickets").fetchone()
                complete = trace["status"] in ("completed", "verified")
                if name == "tracking":
                    complete &= "in transit" in trace.get("answer", "")
                yield dict(case=name, passed=bool(complete and state_ok), **trace)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="qwen2.5-coder:3b")
    p.add_argument("--memory", default="semantic", choices=("semantic","lexical","off"))
    args = p.parse_args()
    os.environ["AF_PROVIDER"] = "ollama"
    provider = Live(args.model)
    with provider.client:
        for result in compare(provider, args.memory):
            print(json.dumps(result), flush=True)

