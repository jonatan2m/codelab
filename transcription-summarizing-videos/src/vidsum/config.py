import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(f"VIDSUM_{name}", default)


@dataclass
class Config:
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", "data")))
    # Transcrição
    whisper_model: str = field(default_factory=lambda: _env("WHISPER_MODEL", "large-v3-turbo"))
    whisper_device: str = field(default_factory=lambda: _env("WHISPER_DEVICE", "auto"))
    # int8_float16 cabe folgado em 6 GB; a GTX 1660 Ti não tem tensor cores p/ fp16 puro
    whisper_compute: str = field(default_factory=lambda: _env("WHISPER_COMPUTE", "int8_float16"))
    language: str | None = field(default_factory=lambda: os.environ.get("VIDSUM_LANGUAGE") or None)
    # LLM / embeddings: backend "ollama" (padrão) ou "openai" (LM Studio, llama.cpp server…)
    backend: str = field(default_factory=lambda: _env("BACKEND", "ollama"))
    llm_url: str = field(default_factory=lambda: _env(
        "LLM_URL", "http://localhost:1234/v1" if _env("BACKEND", "ollama") == "openai" else "http://localhost:11434"))
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL", "qwen2.5:7b"))
    embed_model: str = field(default_factory=lambda: _env("EMBED_MODEL", "bge-m3"))
    # 0 = embeddings na CPU: bge-m3 gera NaN em fp16 nas GTX 16xx. Use -1 (auto) em outras GPUs.
    embed_num_gpu: int = int(_env("EMBED_NUM_GPU", "0"))
    # Capítulos
    window_seconds: int = int(_env("WINDOW_SECONDS", "240"))
    # Mediana da similaridade entre janelas vizinhas ~0.61 (bge-m3 sobre resumos): 0.80 quase nunca funde.
    merge_threshold: float = float(_env("MERGE_THRESHOLD", "0.60"))
    # Teto de duração de um capítulo fundido (evita blocos de 30+ min). 0 = sem limite.
    max_chapter_seconds: int = int(_env("MAX_CHAPTER_SECONDS", "720"))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "vidsum.db"

    @property
    def out_dir(self) -> Path:
        return self.data_dir / "out"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.out_dir, self.tmp_dir):
            d.mkdir(parents=True, exist_ok=True)


VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".flv", ".mp3", ".m4a", ".wav"}
