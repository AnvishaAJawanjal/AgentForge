import argparse
import json
import os
from contextlib import closing
from pathlib import Path
from dotenv import load_dotenv

from .engine import run
from .memory import Memory
from .provider import Live, Unavailable
from .shop import Shop, connect


def main():
    load_dotenv()
    p = argparse.ArgumentParser(description="AgentForge live inference")
    p.add_argument("request", nargs="?")
    p.add_argument("--version", type=int, choices=(1,2,3), default=3)
    p.add_argument("--model")
    p.add_argument("--customer", choices=("C1","C2"), default="C1")
    p.add_argument("--db", default="data/shop.sqlite")
    p.add_argument("--memory", choices=("off","lexical","semantic"), default=os.getenv("AF_MEMORY","semantic"))
    p.add_argument("--grant", action="append", default=[], metavar="refund:O1001")
    p.add_argument("--allow-api", action="store_true")
    p.add_argument("--reset-memory", action="store_true")
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    Path(a.db).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(a.db)) as db:
        if a.reset_memory:
            Memory(db, a.customer, "off", None).reset()
            print("Customer lessons cleared")
            return
        if not a.request and not a.check:
            p.error("Supply a request")
        llm = Live(a.model, a.allow_api)
        with llm.client:
            if a.check:
                print(llm.check())
                return
            shop = Shop(db, a.customer, [tuple(g.split(":")) for g in a.grant])
            result = run(shop, llm, a.request, a.version, a.memory)
            Path("data").mkdir(exist_ok=True)
            with open("data/runs.jsonl", "a", encoding="utf8") as f:
                print(json.dumps(result), file=f)
            print(json.dumps(result, indent=2))
            if result["status"] not in ("completed","verified"):
                raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (Unavailable, ValueError) as error:
        raise SystemExit(str(error)) from None

