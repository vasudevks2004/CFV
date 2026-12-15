import os
from dataclasses import dataclass, field
from pathlib import Path

from local_foundry import preview
from local_foundry.app_paths import data_home, migrate_legacy

ROOT = Path(__file__).resolve().parent.parent
CANDIDATES = ["qwen3.5:9b", "qwen3.5:4b", "gemma4:e4b", "qwen2.5-coder:7b"]


@dataclass
class Config:
    home: Path = field(default_factory=data_home)
    project_root: Path = field(default_factory=lambda: data_home() / "projects")
    ollama_url: str = field(
        default_factory=lambda: os.environ.get(
            "FOUNDRY_OLLAMA_URL",
            "http://" + os.environ.get("OLLAMA_HOST", "127.0.0.1:11434").removeprefix("http://"),
        )
    )
    model: str = "qwen3.5:4b"
    coder: str = "qwen2.5-coder:7b"
    context: int = 4096

    def prepare(self) -> None:
        os.environ["OLLAMA_MAX_LOADED_MODELS"] = "1"
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        if not preview.active() and self.home.resolve() == data_home().resolve():
            migrate_legacy(ROOT / "data", self.home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.project_root.mkdir(parents=True, exist_ok=True)
