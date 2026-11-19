import json
import re

import httpx

from .config import Config


def parse_json(text: str) -> dict:
    """Tolerante: remove <think>…</think> (modelos de raciocínio) e cercas ```json."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    m = re.search(r"\{.*\}", text, flags=re.S)
    return json.loads(m.group(0) if m else text)


class Ollama:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.http = httpx.Client(base_url=cfg.llm_url, timeout=600)

    def check(self) -> None:
        try:
            tags = self.http.get("/api/tags").json()["models"]
        except httpx.HTTPError as e:
            raise SystemExit(f"Ollama não responde em {self.cfg.llm_url} (rode `ollama serve`): {e}")
        have = {m["name"] for m in tags}
        for need in (self.cfg.llm_model, self.cfg.embed_model):
            if not any(h == need or h.split(":")[0] == need for h in have):
                raise SystemExit(f"Modelo ausente. Rode: ollama pull {need}")

    def _chat(self, system: str, user: str, as_json: bool) -> str:
        body = {
            "model": self.cfg.llm_model, "stream": False,
            "options": {"temperature": 0.2, "num_ctx": 8192},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if as_json:
            body["format"] = "json"
        r = self.http.post("/api/chat", json=body)
        r.raise_for_status()
        return r.json()["message"]["content"]

    def chat_json(self, system: str, user: str) -> dict:
        return parse_json(self._chat(system, user, True))

    def chat_text(self, system: str, user: str) -> str:
        return self._chat(system, user, False)

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 32):
            r = self.http.post("/api/embed", json={
                "model": self.cfg.embed_model, "input": texts[i:i + 32],
                "options": {"num_gpu": self.cfg.embed_num_gpu} if self.cfg.embed_num_gpu >= 0 else {}})
            r.raise_for_status()
            out += r.json()["embeddings"]
        return out


class OpenAICompat:
    """LM Studio (http://localhost:1234/v1), llama.cpp server, vLLM… qualquer API estilo OpenAI."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.http = httpx.Client(base_url=cfg.llm_url, timeout=600)

    def check(self) -> None:
        try:
            ids = {m["id"] for m in self.http.get("/models").json()["data"]}
        except httpx.HTTPError as e:
            raise SystemExit(f"API não responde em {self.cfg.llm_url} (LM Studio: aba Developer → Start Server): {e}")
        for need in (self.cfg.llm_model, self.cfg.embed_model):
            if need not in ids:
                raise SystemExit(f"Modelo '{need}' não está disponível. Disponíveis: {sorted(ids)}")

    def _chat(self, system: str, user: str) -> str:
        r = self.http.post("/chat/completions", json={
            "model": self.cfg.llm_model, "temperature": 0.2, "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        })
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

    def chat_json(self, system: str, user: str) -> dict:
        # sem response_format: LM Studio só aceita json_schema; parse_json tolera ruído
        return parse_json(self._chat(system + "\nResponda apenas com o objeto JSON, sem texto extra.", user))

    def chat_text(self, system: str, user: str) -> str:
        return re.sub(r"<think>.*?</think>", "", self._chat(system, user), flags=re.S).strip()

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 32):
            r = self.http.post("/embeddings", json={"model": self.cfg.embed_model, "input": texts[i:i + 32]})
            r.raise_for_status()
            out += [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
        return out


def get_llm(cfg: Config):
    return OpenAICompat(cfg) if cfg.backend == "openai" else Ollama(cfg)
