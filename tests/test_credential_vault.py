"""Real Windows DPAPI; provider responses are in-process account fixtures."""

import os

import httpx
import pytest

from local_foundry.credential_vault import CredentialVault
from local_foundry.plugins import PluginError, PluginManager

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
# Non-secret deterministic credential fixture used to test rejection and redaction.
TOKEN = "fixture-saved-token-never-a-real-account"  # noqa: S105


def fixture_provider(request):
    assert str(request.url) == "https://api.github.com/user"
    assert request.headers["Authorization"] == "Bearer " + TOKEN
    return httpx.Response(200, json={"id": 42, "login": "Local credential fixture"})


def test_connection_remains_memory_only_until_explicit_save(tmp_path):
    vault = CredentialVault(tmp_path / "connections")
    manager = PluginManager(vault=vault, transport=httpx.MockTransport(fixture_provider))
    try:
        manager.connect("github", TOKEN)
        assert not vault.available("github")
        assert not vault.folder.exists()
        manager.remember("github")
        assert vault.available("github")
        assert TOKEN.encode() not in (vault.folder / "github.dpapi").read_bytes()
        assert vault.load("github") == {"token": TOKEN, "endpoint": "", "api_key": ""}
    finally:
        manager.close()


def test_saved_connection_survives_close_but_reconnect_is_verified_and_disconnect_forgets(tmp_path):
    vault = CredentialVault(tmp_path / "connections")
    calls = []

    def verified(request):
        calls.append(request.url)
        return fixture_provider(request)

    original = PluginManager(vault=vault, transport=httpx.MockTransport(verified))
    original.connect("github", TOKEN)
    original.remember("github")
    original.close()
    reopened = PluginManager(vault=CredentialVault(vault.folder), transport=httpx.MockTransport(verified))
    try:
        assert reopened.connection("github") is None
        assert reopened.saved("github")
        assert reopened.reconnect("github").account == "Local credential fixture"
        assert len(calls) == 2
        reopened.disconnect("github")
        assert not reopened.saved("github")
        assert reopened.connection("github") is None
    finally:
        reopened.close()


def test_corrupt_saved_connection_fails_without_exposing_credential(tmp_path):
    vault = CredentialVault(tmp_path)
    vault.save("github", {"token": TOKEN, "endpoint": "", "api_key": ""})
    target = tmp_path / "github.dpapi"
    broken = bytearray(target.read_bytes())
    broken[len(broken) // 2] ^= 1
    target.write_bytes(broken)
    manager = PluginManager(vault=vault)
    try:
        with pytest.raises(PluginError, match="could not be unlocked") as error:
            manager.reconnect("github")
        assert TOKEN not in str(error.value)
        assert target.read_bytes() == broken
    finally:
        manager.close()


def test_saved_provider_name_cannot_escape_vault(tmp_path):
    vault = CredentialVault(tmp_path / "connections")
    with pytest.raises(ValueError):
        vault.save("../outside", {"token": TOKEN, "endpoint": "", "api_key": ""})
    assert not list(tmp_path.glob("*.dpapi"))
    assert not list(vault.folder.glob("*.tmp"))
