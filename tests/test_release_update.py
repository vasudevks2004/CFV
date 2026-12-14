import hashlib
import json
import stat
import zipfile

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from local_foundry.release_update import install_release, install_status, rollback_release, verify_release


@pytest.fixture
def key():
    private = Ed25519PrivateKey.generate()
    return private, private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )


def package(path, private, version="1.2.0", contents=None, change_manifest=None, extra=None):
    contents = contents or {
        "naadan.ai.exe": b"test fixture executable, never launched",
        "_internal/resource.txt": b"verified resource",
    }
    manifest = {
        "format": 1,
        "app": "naadan.ai",
        "version": version,
        "platform": "windows-x86_64",
        "entry": "naadan.ai.exe",
        "files": [
            {"path": name, "size": len(content), "sha256": hashlib.sha256(content).hexdigest()}
            for name, content in contents.items()
        ],
    }
    if change_manifest:
        change_manifest(manifest)
    raw = json.dumps(manifest, sort_keys=True).encode()
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", raw)
        archive.writestr("manifest.sig", private.sign(raw))
        for name, content in contents.items():
            archive.writestr("payload/" + name, content)
        if extra:
            extra(archive)
    return path


def test_verified_install_keeps_previous_versions_and_rollback_rechecks_them(tmp_path, key):
    private, public = key
    root = tmp_path / "installed"
    data = tmp_path / "app-data"
    data.mkdir()
    (data / "private.sqlite3").write_bytes(b"user data must stay untouched")
    first = install_release(package(tmp_path / "first.zip", private), root, public_key=public)
    assert first.is_file()
    assert install_status(root)["current"]["version"] == "1.2.0"
    second = install_release(package(tmp_path / "second.zip", private, "1.2.1"), root, public_key=public)
    assert second != first and first.is_file()
    assert install_status(root)["previous"]["version"] == "1.2.0"
    assert rollback_release(root, public_key=public) == first
    assert install_status(root)["current"]["version"] == "1.2.0"
    assert (data / "private.sqlite3").read_bytes() == b"user data must stay untouched"


def test_wrong_signer_and_payload_tamper_never_activate_an_update(tmp_path, key):
    private, public = key
    root = tmp_path / "installed"
    first = install_release(package(tmp_path / "first.zip", private), root, public_key=public)
    original = install_status(root)
    wrong = package(tmp_path / "wrong.zip", Ed25519PrivateKey.generate(), "1.2.1")
    with pytest.raises(ValueError, match="signature"):
        install_release(wrong, root, public_key=public)
    tampered = tmp_path / "tampered.zip"
    source = package(tmp_path / "valid.zip", private, "1.2.1")
    with zipfile.ZipFile(source) as original_archive, zipfile.ZipFile(tampered, "w") as target:
        for item in original_archive.infolist():
            content = original_archive.read(item.filename)
            if item.filename == "payload/_internal/resource.txt":
                content = b"badly changed data"
            target.writestr(item, content)
    with pytest.raises(ValueError):
        install_release(tampered, root, public_key=public)
    assert install_status(root) == original
    assert first.is_file()
    assert list(root.glob(".install-*")) == []


@pytest.mark.parametrize(
    "name",
    [
        "../escape.exe",
        "/absolute.exe",
        "C:/drive.exe",
        "a\\b.dll",
        "folder/../escape",
        "NUL.txt",
        "trailing.",
        "folder//empty",
        ".release-manifest.json",
    ],
)
def test_signed_unsafe_paths_are_rejected_before_extraction(tmp_path, key, name):
    private, public = key
    source = package(tmp_path / "bad.zip", private, contents={"naadan.ai.exe": b"exe", name: b"unsafe"})
    with pytest.raises(ValueError):
        install_release(source, tmp_path / "installed", public_key=public)
    assert not (tmp_path / "escape.exe").exists()
    assert not (tmp_path / "installed/current.json").exists()


def test_duplicate_case_paths_and_symlink_archive_entries_are_rejected(tmp_path, key):
    private, public = key
    case = package(
        tmp_path / "case.zip", private, contents={"naadan.ai.exe": b"exe", "A.txt": b"a", "a.txt": b"b"}
    )
    with pytest.raises(ValueError, match="duplicate"):
        verify_release(case, public)

    def link(archive):
        item = zipfile.ZipInfo("payload/link")
        item.create_system = 3
        item.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(item, "../escape")

    source = package(tmp_path / "link.zip", private, extra=link)
    with pytest.raises(ValueError, match="link"):
        verify_release(source, public)


def test_rollback_refuses_a_modified_previous_installation(tmp_path, key):
    private, public = key
    root = tmp_path / "installed"
    first = install_release(package(tmp_path / "first.zip", private), root, public_key=public)
    install_release(package(tmp_path / "second.zip", private, "1.2.1"), root, public_key=public)
    first.write_bytes(b"changed executable")
    with pytest.raises(ValueError, match="verification|size"):
        rollback_release(root, public_key=public)
    assert install_status(root)["current"]["version"] == "1.2.1"


def test_rollback_refuses_unlisted_dll_injection(tmp_path, key):
    private, public = key
    root = tmp_path / "installed"
    first = install_release(package(tmp_path / "first.zip", private), root, public_key=public)
    install_release(package(tmp_path / "second.zip", private, "1.2.1"), root, public_key=public)
    (first.parent / "unlisted.dll").write_bytes(b"not signed or approved")
    with pytest.raises(ValueError, match="file list"):
        rollback_release(root, public_key=public)
    assert install_status(root)["current"]["version"] == "1.2.1"


def test_missing_unknown_and_oversized_payload_metadata_are_rejected(tmp_path, key):
    private, public = key

    def oversized(manifest):
        manifest["files"][0]["size"] = 10 * 1024**3

    source = package(tmp_path / "oversized.zip", private, change_manifest=oversized)
    with pytest.raises(ValueError, match="large"):
        verify_release(source, public)
    source = package(
        tmp_path / "extra.zip",
        private,
        extra=lambda archive: archive.writestr("payload/unlisted.dll", b"unknown"),
    )
    with pytest.raises(ValueError, match="file list"):
        verify_release(source, public)


def test_no_rollback_available_does_not_create_an_installation(tmp_path, key):
    with pytest.raises(ValueError, match="No previous"):
        rollback_release(tmp_path / "absent", public_key=key[1])
    assert not (tmp_path / "absent").exists()


def test_update_retargets_only_an_existing_owned_login_entry(tmp_path):
    from local_foundry.release_update import updated_login_command

    root = tmp_path / "installed app"
    previous, current = root / "releases/old/naadan.ai.exe", root / "releases/new/naadan.ai.exe"
    result = updated_login_command(f'"{previous}" --background', current, root)
    assert str(current) in result
    assert "--background" in result
    assert str(previous) not in result


def test_update_does_not_enable_login_start_or_change_an_unrelated_entry(tmp_path):
    from local_foundry.release_update import updated_login_command

    root = tmp_path / "installed"
    current = root / "releases/new/naadan.ai.exe"
    assert updated_login_command("", current, root) is None
    assert updated_login_command(str(tmp_path / "another.exe"), current, root) is None
