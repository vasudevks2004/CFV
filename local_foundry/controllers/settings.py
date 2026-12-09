"""Local runtime settings use cases with no widget or display dependencies."""

import os
from collections.abc import Callable, MutableMapping
from pathlib import Path
from typing import Protocol

from local_foundry.config import Config
from local_foundry.ollama import Ollama
from local_foundry.runtime_health import RuntimeHealth
from local_foundry.storage import Store


class ApiReplacer(Protocol):
    def replace_api(self, api: Ollama) -> None: ...


class SettingsController:
    def __init__(
        self,
        config: Config,
        store: Store,
        *,
        environ: MutableMapping[str, str] | None = None,
        api_factory: Callable[[str], Ollama] = Ollama,
        health_factory: Callable[[str, Path], RuntimeHealth] = RuntimeHealth,
    ) -> None:
        self.config, self.store = config, store
        self.environ = environ if environ is not None else os.environ
        self.api_factory, self.health_factory = api_factory, health_factory

    def select_model(self, value: str, *, busy: bool) -> None:
        if busy:
            raise RuntimeError("Finish or stop the active task before changing its model.")
        self.store.set_setting("model", value)
        self.config.model = value

    def create_api(self, endpoint: str) -> Ollama:
        return self.api_factory(endpoint.strip())

    def replace_client(self, mobile: ApiReplacer, current: Ollama, replacement: Ollama) -> None:
        mobile.replace_api(replacement)
        current.client.close()

    def create_health(self, api: Ollama) -> RuntimeHealth:
        return self.health_factory(api.url, self.config.home)

    def save_runtime_settings(self, url: str, coder: Callable[[], str], context: Callable[[], int]) -> None:
        self.config.ollama_url = url
        self.config.coder = coder().strip()
        self.config.context = context()
        for key, value in (
            ("ollama_url", url),
            ("coder", self.config.coder),
            ("context", self.config.context),
        ):
            self.store.set_setting(key, value)

    def save_login_start(self, enabled: bool, apply: Callable[[bool], None]) -> None:
        apply(enabled)
        self.store.set_setting("login_start", enabled)

    def select_tools_runtime(self, filename: str) -> bool:
        if not filename or Path(filename).name.casefold() != "python.exe":
            return False
        self.store.set_setting("tool_python", filename)
        self.environ["NAADAN_TOOL_PYTHON"] = filename
        source = Path(filename).parent.parent.parent
        if (source / "web-tools").is_dir():
            self.store.set_setting("tool_home", str(source))
            self.environ["NAADAN_TOOL_HOME"] = str(source)
        if (source / "models").is_dir():
            self.store.set_setting("model_home", str(source / "models"))
            self.environ["NAADAN_MODEL_HOME"] = str(source / "models")
        return True
