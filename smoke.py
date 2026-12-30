"""Explicit, local-only inference probe."""
import os
from agentforge.provider import Live

if __name__ == "__main__":
    os.environ.update(AF_PROVIDER="ollama", AF_URL="http://127.0.0.1:11434")
    for model in ("qwen2.5-coder:3b", "qwen2.5-coder:1.5b"):
        llm = Live(model)
        with llm.client:
            print(model, llm.check(), flush=True)
            result = llm.decide('Select a tool for "Track shipment for order O1001". '
                                'Return JSON {"tool":"shipment" or "product","target":"order ID"}.')
            print(result, "tokens", llm.tokens, flush=True)
    with Live().client as client:
        print(client.get("api/ps").json())
    llm = Live()
    with llm.client:
        print(llm.embed_model, len(llm.embed("Track a shipment")), "dimensions")

