"""Composition at the UI boundary, including the interactive recovery hook."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from local_foundry.automation import Recipes
from local_foundry.config import Config
from local_foundry.credential_vault import CredentialVault
from local_foundry.data_recovery import open_store
from local_foundry.integrations import Integrations
from local_foundry.mobile_bridge import MobileBridge
from local_foundry.ollama import Ollama
from local_foundry.plugins import PluginManager
from local_foundry.security import Approvals, FolderPolicy
from local_foundry.storage import Store
from local_foundry.workflow import PortfolioWorkflow


@dataclass(frozen=True)
class ServiceCallbacks:
    network: Callable[[str], None]
    recipe: Callable[[int], None]
    mobile_changed: Callable[[], None]
    desktop_busy: Callable[[], bool]
    runtime_status: Callable[[], dict]


@dataclass
class RuntimeServices:
    config: Config
    store: Store
    api: Ollama
    approvals: Approvals
    policy: FolderPolicy
    workflow: PortfolioWorkflow
    mobile: MobileBridge
    integrations: Integrations
    plugins: PluginManager
    recipes: Recipes


def prepare_config(config: Config, store: Store) -> None:
    for key in ("ollama_url", "model", "coder", "context"):
        setattr(config, key, store.setting(key, getattr(config, key)))
    tool_python = store.setting("tool_python")
    if isinstance(tool_python, str) and Path(tool_python).is_file():
        os.environ["NAADAN_TOOL_PYTHON"] = tool_python
    for key in ("tool_home", "model_home"):
        folder = store.setting(key)
        if isinstance(folder, str) and Path(folder).is_dir():
            os.environ["NAADAN_" + key.upper()] = folder


def create_services(config: Config, callbacks: ServiceCallbacks, plugin_factory: Callable) -> RuntimeServices:
    config.prepare()
    store = open_store(config.home / "foundry.sqlite3")
    prepare_config(config, store)
    api = Ollama(config.ollama_url)
    approvals = Approvals()
    policy = FolderPolicy([config.project_root])
    workflow = PortfolioWorkflow(config, api, store)
    mobile = MobileBridge(
        api,
        store,
        config,
        desktop_busy=callbacks.desktop_busy,
        changed=callbacks.mobile_changed,
        indicator=callbacks.network,
        runtime_status=callbacks.runtime_status,
    )
    return RuntimeServices(
        config,
        store,
        api,
        approvals,
        policy,
        workflow,
        mobile,
        Integrations(approvals, callbacks.network),
        plugin_factory(callbacks.network, vault=CredentialVault(config.home / "connections")),
        Recipes(store, callbacks.recipe),
    )
