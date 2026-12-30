import os
import time
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tool: Literal["order", "shipment", "product", "policy", "eligibility",
                  "refund", "ticket", "finish", "clarify", "unsupported"]
    target: str = Field(max_length=32)


class Unavailable(Exception):
    pass


class Provider(Protocol):
    kind: str
    model: str
    embed_model: str
    retries: int
    tokens: int
    measured: bool

    def decide(self, prompt: str) -> Decision: ...
    def embed(self, text: str) -> list[float]: ...
    def check(self) -> list[str]: ...


class Live:
    def __init__(self, model=None, remote=False):
        self.kind = os.getenv("AF_PROVIDER", "ollama")
        if self.kind not in ("ollama", "openai"):
            raise ValueError("Unknown provider")
        self.local = self.kind == "ollama"
        self.model = model or os.getenv("AF_MODEL", "qwen2.5-coder:3b")
        self.embed_model = os.getenv("AF_EMBED_MODEL", "all-minilm:latest")
        secret = os.getenv("AF_API_KEY")
        if secret and any(secret in name for name in (self.model, self.embed_model)):
            raise ValueError("Do not include credentials in model identifiers")
        url = os.getenv("AF_URL", "http://127.0.0.1:11434").rstrip("/")
        if self.local:
            if httpx.URL(url).host not in ("localhost", "127.0.0.1", "::1"):
                raise ValueError("Use a loopback Ollama URL")
        elif not remote or not os.getenv("AF_URL"):
            raise ValueError("OpenAI mode requires explicit AF_URL and --allow-api")
        key = os.getenv("AF_API_KEY") if not self.local else None
        self.client = httpx.Client(base_url=url + "/", trust_env=False,
            timeout=max(1, min(300, float(os.getenv("AF_TIMEOUT", "120")))),
            headers={"Authorization": "Bearer " + key} if key else {})
        self.limit = max(0, min(3, int(os.getenv("AF_RETRIES", "1"))))
        self.retries = 0
        self.tokens = 0
        self.measured = False

    def request(self, path, payload=None):
        for i in range(self.limit + 1):
            try:
                r = (self.client.get(path) if payload is None else
                     self.client.post(path, json=payload))
                r.raise_for_status()
                data = r.json()
                if not isinstance(data, dict):
                    raise ValueError()
                return data
            except (httpx.HTTPError, ValueError) as exc:
                if isinstance(exc, httpx.HTTPStatusError) and r.status_code < 500 and r.status_code != 429:
                    break
                if i < self.limit:
                    self.retries += 1
                    time.sleep(.25 * (2 ** i))
        raise Unavailable("Provider unavailable or rejected request")

    def check(self):
        if self.local:
            caps = self.request("api/show", {"model": self.model}).get("capabilities", [])
            if "completion" in caps:
                return caps
        elif any(m.get("id") == self.model for m in self.request("models").get("data", [])):
            return ["listed"]
        raise Unavailable("Model missing or incompatible")

    def embed(self, text):
        if not self.local:
            raise Unavailable("Select lexical memory for API mode")
        data = self.request("api/embed", dict(model=self.embed_model, input=text, keep_alive=0))
        self.count(data)
        vectors = data.get("embeddings")
        if not vectors or not vectors[0] or not all(isinstance(x,(float,int)) for x in vectors[0]):
            raise Unavailable("No valid embedding")
        return vectors[0]

    def count(self, data):
        usage = data.get("usage") or {}
        for n in (data.get("prompt_eval_count"), data.get("eval_count"), usage.get("total_tokens")):
            if isinstance(n, int):
                self.measured = True
                self.tokens += n

    def decide(self, prompt):
        body = dict(model=self.model, stream=False,
                    messages=[dict(role="user", content=prompt)])
        if self.local:
            data = self.request("api/chat", dict(**body, format=Decision.model_json_schema(),
                keep_alive=0, options=dict(temperature=0, num_ctx=2048, num_predict=100)))
        else:
            data = self.request("chat/completions", dict(**body, temperature=0,
                max_tokens=100, response_format={"type": "json_object"}))
        self.count(data)
        try:
            msg = data["message"] if self.local else data["choices"][0]["message"]
            return Decision.model_validate_json(msg["content"])
        except (KeyError, IndexError, TypeError, ValidationError):
            raise ValueError("Invalid decision") from None

