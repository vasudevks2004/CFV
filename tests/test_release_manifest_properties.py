"""Generated signed fixtures exercise parsers without changing the trusted release key."""

import hashlib
import json
from pathlib import PurePosixPath

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from hypothesis import given, settings
from hypothesis import strategies as st

from local_foundry.release_manifest import MAX_BYTES, MAX_FILES, VERSION, _manifest, _path

PROPERTY = settings(max_examples=120, derandomize=True, database=None, deadline=None)
SEGMENT = st.from_regex(r"[a-z][a-z0-9_-]{0,10}", fullmatch=True).map(lambda value: "asset_" + value)
SAFE_PATH = st.lists(SEGMENT, min_size=1, max_size=4).map(lambda parts: "/".join(parts) + ".dat")
JSON_SCALAR = st.none() | st.booleans() | st.integers(-(2**128), 2**128) | st.text(max_size=40)
JSON_VALUE = st.recursive(
    JSON_SCALAR,
    lambda children: (
        st.lists(children, max_size=5) | st.dictionaries(st.text(max_size=20), children, max_size=5)
    ),
    max_leaves=20,
)
RESERVED_DEVICES = {"CON", "PRN", "AUX", "NUL"} | {
    prefix + digit for prefix in ("COM", "LPT") for digit in "123456789¹²³"
}


@pytest.fixture(scope="module")
def manifest_key():
    # An ephemeral test signer; never a saved or application-trusted private key.
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return private, public


def signed_parse(value, key):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=True).encode()
    return _manifest(raw, key[0].sign(raw), key[1])


def fixture_manifest(files=None, version="1.2.3"):
    return {
        "format": 1,
        "app": "naadan.ai",
        "version": version,
        "platform": "windows-x86_64",
        "entry": "naadan.ai.exe",
        "files": files
        if files is not None
        else [{"path": "naadan.ai.exe", "size": 0, "sha256": hashlib.sha256(b"").hexdigest()}],
    }


def assert_safe_path(value):
    assert value and not PurePosixPath(value).is_absolute()
    assert "\\" not in value and ":" not in value and "\0" not in value
    parts = value.split("/")
    assert all(part not in {"", ".", ".."} and part.rstrip(" .") == part for part in parts)
    assert all(ord(char) >= 32 and char not in '<>"|?*' for part in parts for char in part)
    assert all(part.split(".")[0].upper() not in RESERVED_DEVICES for part in parts)


def assert_manifest_contract(value):
    assert value["format"] == 1 and value["app"] == "naadan.ai"
    assert value["entry"] == "naadan.ai.exe" and value["platform"] == "windows-x86_64"
    assert VERSION.fullmatch(value["version"])
    assert 1 <= len(value["files"]) <= MAX_FILES
    folded = set()
    total = 0
    for item in value["files"]:
        assert set(item) == {"path", "size", "sha256"}
        assert_safe_path(item["path"])
        assert item["path"].casefold() not in folded
        folded.add(item["path"].casefold())
        assert type(item["size"]) is int and item["size"] >= 0
        total += item["size"]
        assert len(item["sha256"]) == 64 and all(c in "0123456789abcdef" for c in item["sha256"])
    assert total <= MAX_BYTES and "naadan.ai.exe" in folded


@PROPERTY
@given(path=SAFE_PATH)
def test_generated_safe_release_paths_are_unchanged_and_idempotent(path):
    assert _path(path) == path
    assert _path(_path(path)) == path
    assert_safe_path(path)


@PROPERTY
@given(value=JSON_SCALAR | st.lists(JSON_SCALAR, max_size=4))
def test_arbitrary_release_path_data_is_rejected_or_safe(value):
    try:
        result = _path(value)
    except ValueError:
        return
    assert isinstance(value, str)
    assert_safe_path(result)
    assert _path(result) == result


@PROPERTY
@given(
    path=SAFE_PATH,
    unsafe=st.sampled_from(["../", "/", "C:/", "folder//", "folder/./", "folder/../", "\\", "\0"]),
)
def test_traversal_absolute_and_ambiguous_release_paths_are_rejected(path, unsafe):
    with pytest.raises(ValueError):
        _path(unsafe + path)


@PROPERTY
@given(
    name=st.sampled_from(sorted(RESERVED_DEVICES)), lower=st.booleans(), suffix=st.sampled_from(["", ".txt"])
)
def test_release_device_names_are_rejected_case_insensitively(name, lower, suffix):
    with pytest.raises(ValueError):
        _path("nested/" + (name.lower() if lower else name) + suffix)


@PROPERTY
@given(
    payloads=st.lists(
        st.tuples(SAFE_PATH, st.binary(max_size=1024)), max_size=5, unique_by=lambda row: row[0]
    ),
    version=st.tuples(*(st.integers(min_value=0, max_value=99999) for _ in range(3))),
)
def test_valid_generated_signed_manifests_round_trip(manifest_key, payloads, version):
    files = fixture_manifest()["files"] + [
        {"path": name, "size": len(content), "sha256": hashlib.sha256(content).hexdigest()}
        for name, content in payloads
    ]
    manifest = fixture_manifest(files, ".".join(map(str, version)))
    result = signed_parse(manifest, manifest_key)
    assert result == manifest
    assert_manifest_contract(result)


@PROPERTY
@given(value=JSON_VALUE)
def test_arbitrary_correctly_signed_json_is_rejected_or_matches_the_contract(manifest_key, value):
    try:
        result = signed_parse(value, manifest_key)
    except ValueError:
        return
    assert_manifest_contract(result)


@PROPERTY
@given(raw=st.binary(max_size=2048))
def test_arbitrary_correctly_signed_bytes_do_not_escape_parser_errors(manifest_key, raw):
    try:
        result = _manifest(raw, manifest_key[0].sign(raw), manifest_key[1])
    except ValueError:
        return
    assert_manifest_contract(result)


@PROPERTY
@given(position=st.integers(min_value=0, max_value=100000), bit=st.integers(min_value=0, max_value=7))
def test_any_unsigned_manifest_byte_change_is_rejected(manifest_key, position, bit):
    raw = json.dumps(fixture_manifest(), sort_keys=True).encode()
    signature = manifest_key[0].sign(raw)
    changed = bytearray(raw)
    changed[position % len(changed)] ^= 1 << bit
    with pytest.raises(ValueError, match="signature"):
        _manifest(bytes(changed), signature, manifest_key[1])


@PROPERTY
@given(field=st.sampled_from(["format", "app", "version", "platform", "entry", "files"]))
def test_duplicate_signed_top_level_fields_are_rejected(manifest_key, field):
    manifest = fixture_manifest()
    raw = ("{" + json.dumps(field) + ":" + json.dumps(manifest[field]) + ",").encode()
    raw += json.dumps(manifest).encode()[1:]
    with pytest.raises(ValueError, match="unreadable"):
        _manifest(raw, manifest_key[0].sign(raw), manifest_key[1])


@PROPERTY
@given(path=SAFE_PATH)
def test_case_colliding_payload_paths_are_rejected(manifest_key, path):
    files = fixture_manifest()["files"]
    files += [
        {"path": name, "size": 0, "sha256": hashlib.sha256(b"").hexdigest()} for name in (path, path.upper())
    ]
    with pytest.raises(ValueError, match="duplicate"):
        signed_parse(fixture_manifest(files), manifest_key)


@PROPERTY
@given(size=st.one_of(st.booleans(), st.integers(-(2**128), -1), st.none(), st.text(max_size=20)))
def test_signed_invalid_file_sizes_are_rejected(manifest_key, size):
    manifest = fixture_manifest()
    manifest["files"][0]["size"] = size
    with pytest.raises(ValueError):
        signed_parse(manifest, manifest_key)


@PROPERTY
@given(size=st.integers(min_value=MAX_BYTES + 1, max_value=MAX_BYTES * 100))
def test_signed_oversized_payloads_are_rejected(manifest_key, size):
    manifest = fixture_manifest()
    manifest["files"][0]["size"] = size
    with pytest.raises(ValueError, match="large"):
        signed_parse(manifest, manifest_key)


@PROPERTY
@given(signature=st.binary(max_size=96).filter(lambda value: len(value) != 64))
def test_invalid_signature_lengths_are_rejected(manifest_key, signature):
    with pytest.raises(ValueError, match="invalid"):
        _manifest(json.dumps(fixture_manifest()).encode(), signature, manifest_key[1])


@PROPERTY
@given(field=st.sampled_from(["path", "size", "sha256"]))
def test_duplicate_signed_file_metadata_fields_are_rejected(manifest_key, field):
    manifest = fixture_manifest()
    item = manifest["files"][0]
    duplicate = "{" + json.dumps(field) + ":" + json.dumps(item[field]) + "," + json.dumps(item)[1:]
    marker = json.dumps(manifest["files"])
    raw = json.dumps(manifest).replace(marker, "[" + duplicate + "]").encode()
    with pytest.raises(ValueError, match="unreadable"):
        _manifest(raw, manifest_key[0].sign(raw), manifest_key[1])


@PROPERTY
@given(
    digest=st.none()
    | st.booleans()
    | st.integers(-(2**128), 2**128)
    | st.text(max_size=63)
    | st.text(min_size=65, max_size=75)
    | st.just("G" * 64)
)
def test_signed_invalid_file_digests_are_rejected(manifest_key, digest):
    manifest = fixture_manifest()
    manifest["files"][0]["sha256"] = digest
    with pytest.raises(ValueError):
        signed_parse(manifest, manifest_key)


@PROPERTY
@given(
    reserved=st.sampled_from([".release-manifest.json", ".release-signature"]),
    upper=st.booleans(),
    suffix=st.sampled_from(["", "/payload.dat"]),
)
def test_signed_reserved_metadata_payloads_are_rejected(manifest_key, reserved, upper, suffix):
    manifest = fixture_manifest()
    name = (reserved.upper() if upper else reserved) + suffix
    manifest["files"].append({"path": name, "size": 0, "sha256": hashlib.sha256(b"").hexdigest()})
    with pytest.raises(ValueError, match="reserved"):
        signed_parse(manifest, manifest_key)


@PROPERTY
@given(content=st.binary(max_size=1024))
def test_a_manifest_signed_by_another_key_is_not_trusted(manifest_key, content):
    manifest = fixture_manifest()
    manifest["files"][0].update(size=len(content), sha256=hashlib.sha256(content).hexdigest())
    raw = json.dumps(manifest).encode()
    other = Ed25519PrivateKey.generate()
    with pytest.raises(ValueError, match="signature"):
        _manifest(raw, other.sign(raw), manifest_key[1])
