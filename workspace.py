"""Local playground adapter and read-only experiment views."""
import json
from contextlib import closing
from pathlib import Path
from threading import Lock

import httpx

from agentforge.engine import run
from agentforge.provider import Live, Unavailable
from agentforge.shop import Shop, connect

ROOT = Path(__file__).resolve().parent / "data" / "experiments"
RECORDINGS = Path(__file__).resolve().parent / "recordings"
MODELS = ("qwen2.5-coder:3b", "qwen2.5-coder:1.5b")
EMBED = "all-minilm:latest"
AGENTS = {1: "V1 Baseline", 2: "V2 Verified", 3: "V3 Adaptive"}
LOCK = Lock()


def installed():
    # Tags are metadata only. Never call chat, embed or pull during discovery.
    try:
        with httpx.Client(timeout=2, trust_env=False) as client:
            response = client.get("http://127.0.0.1:11434/api/tags")
            response.raise_for_status()
            return {row["name"] for row in response.json()["models"]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


def execute(snapshot, version, model, request, grant, mode):
    if model not in MODELS or not LOCK.acquire(blocking=False):
        raise Unavailable("Local model unavailable or busy. Try again shortly.")
    try:
        provider = Live(model)
        with provider.client, closing(connect(":memory:")) as db:
            if provider.client.base_url != httpx.URL("http://127.0.0.1:11434/") or not provider.local:
                raise Unavailable("The playground requires local Ollama on 127.0.0.1:11434.")
            provider.embed_model = EMBED
            provider.check()
            if snapshot:
                db.deserialize(snapshot)
            shop = Shop(db, "C1", [grant] if grant else [])
            result = run(shop, provider, request, version, mode)
            return result, db.serialize()
    finally:
        LOCK.release()


def reports(root=None):
    """Keep the reviewed copies authoritative when a local run has the same ID."""
    if root is None:
        indexed = {}
        for folder in (ROOT, RECORDINGS):
            for path, doc in reports(folder):
                indexed[doc["config"]["id"]] = (path, doc)
        for run_id in sorted(indexed, reverse=True):
            yield indexed[run_id]
        return
    for path in sorted(root.glob("*/results.json"), reverse=True):
        try:
            doc = json.loads(path.read_text(encoding="utf8"))
            if doc["config"]["id"] != path.parent.name or doc["config"]["provider"] != "ollama" or not doc["results"]:
                continue
            if not doc["summary"] or any(r["trace"]["provider"] != "ollama" for r in doc["results"]):
                continue
            yield path.parent, doc
        except (ValueError, KeyError, TypeError, OSError):
            continue


def lessons(rows):
    # Saved exports contain retrieval matches, not the original memory database.
    by_id = {r["trace"]["task_id"]: r for r in rows}
    found = {}
    for row in rows:
        for score, source, strategy in row["trace"].get("retrieval", []):
            origin = by_id.get(source)
            if not origin or origin["split"] != "dev" or not origin["completed"] or origin["status"] != "verified":
                continue
            item = found.setdefault((source, strategy), {"origin":origin, "strategy":strategy, "hits":[]})
            item["hits"].append((row, score))
    return list(found.values())

