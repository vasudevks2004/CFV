"""Resolve the same persisted loopback endpoint as the GUI, without creating a window."""

import json
import sqlite3

from local_foundry.config import Config
from local_foundry.ollama import Ollama


def endpoint() -> str:
    config = Config()
    value = config.ollama_url
    path = config.home / "foundry.sqlite3"
    if path.exists():
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as database:
            row = database.execute("SELECT value FROM settings WHERE key=?", ("ollama_url",)).fetchone()
            if row:
                value = json.loads(row[0])
    api = Ollama(value)
    api.client.close()
    return api.url


if __name__ == "__main__":
    print(endpoint())
