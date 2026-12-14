"""Scrub exported text evidence. Without --write, report findings and exit nonzero."""

import argparse
import json
import os
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

TEXT_FORMATS = {".md", ".txt", ".csv", ".json"}
REDACTED = "[redacted]"
SEPARATOR = r"[\\/]+"
USER = r"[^\\/\r\n`<>:\"|]+?"
HOME = rf"(?:file:/*)?[A-Z]:{SEPARATOR}Users{SEPARATOR}{USER}(?=[\\/]|[`<>\"\r\n]|$)"
RULES = (
    (rf"{HOME}{SEPARATOR}OneDrive{SEPARATOR}Desktop{SEPARATOR}CFV\b", "<checkout>"),
    (rf"{HOME}{SEPARATOR}AppData{SEPARATOR}Local\b", "%LOCALAPPDATA%"),
    (rf"{HOME}{SEPARATOR}AppData{SEPARATOR}Roaming\b", "%APPDATA%"),
    (rf"{HOME}{SEPARATOR}OneDrive{SEPARATOR}Desktop\b", "<desktop>"),
    (HOME, "%USERPROFILE%"),
    (r"This checkout is under OneDrive", "This checkout uses a synced folder"),
    (r"\*\*\d+(?:\.\d+)? GB\*\* free", "[available disk space]"),
    (r"(?<![\w:/])/(?:Users|home)/[\w.-]+(?=/)", "<home>"),
    (r"https?://(?:chatgpt\.com|chat\.openai\.com)/share/[\w-]+", "[private conversation]"),
    (r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b", "[email]"),
    (r"(?<![\w.])(?:10\.\d+|192\.168|169\.254|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+(?:/\d+)?\b", "<lan>"),
    (r"\b(?:localhost|127\.0\.0\.1):(?:11435|49[2-9]\d{2}|[56]\d{4})(?!\d)", "localhost:<port>"),
    (r"\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b", "[record-id]"),
    (r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b", "[mac-address]"),
    (r"\b(?:NVIDIA\s+)?(?:GeForce\s+)?RTX\s+\d{4}(?:\s+(?:Ti|Laptop GPU))*\b", "[test GPU]"),
    (r"\d+(?:\.\d+)?\s+(?:GB|GiB)\s+(?:physical RAM|nominal VRAM)", "[device capacity]"),
    (r"\bNAADAN1:[A-Za-z0-9_=-]+|\bnaadan://pair\?[^\s\x22`<>]+", "[pairing code]"),
    (r"\bBearer[ \t]+[A-Za-z0-9._~+/=-]+", "[authorization]"),
    (r"\bemulator-\d{4,5}\b", "[emulator]"),
)
PATTERNS = tuple((re.compile(pattern, re.IGNORECASE), replacement) for pattern, replacement in RULES)
SENSITIVE_FIELD = re.compile(
    r"^(?:access_token|refresh_token|token|api_key|secret|password|authorization|pairing_code|"
    r"private_key|ssid|hostname|computer_name|device_serial|serial_number|"
    r"active_adapters|interface|subnet|owned_emulator_port|ram_total_mb|vram_total_mb|ram_bytes|"
    r"firewall_profiles_enabled|port|network_profile|repair_backup|hardware|available_(?:disk|ram)_bytes|"
    r"conversation_id|running_user_sessions|"
    r"(?:.*_)?pid(?:_.*)?|(?:running|reopened)_process_id|"
    r"prompt|effective_prompt|question|raw_answer|delivered_answer|answer|content|text|output)$",
    re.IGNORECASE,
)


def clean_text(value: str, identifiers: Iterable[str] = ()) -> str:
    for pattern, replacement in PATTERNS:
        value = pattern.sub(replacement, value)
    for identifier in identifiers:
        value = re.sub(rf"(?<!\w){re.escape(identifier)}(?!\w)", "[account]", value, flags=re.IGNORECASE)
    return value


def clean_json(value: Any, identifiers: tuple[str, ...]) -> Any:
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            new_key = clean_text(key, identifiers)
            if new_key in result:
                raise ValueError("Redacting an object key would merge evidence records; review manually.")
            if SENSITIVE_FIELD.fullmatch(key) and item not in (None, "", [], {}):
                result[new_key] = REDACTED
            else:
                result[new_key] = clean_json(item, identifiers)
        return result
    if isinstance(value, list):
        return [clean_json(item, identifiers) for item in value]
    if isinstance(value, str):
        return clean_text(value, identifiers)
    return value


def scrub(path: Path, identifiers: tuple[str, ...]) -> bytes:
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    if "\x00" in text:
        raise ValueError("Binary data needs manual review.")
    if re.search(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----", text):
        raise ValueError("Key material needs manual review.")
    if path.suffix.lower() == ".json":
        original = json.loads(text)
        result = clean_json(original, identifiers)
        if result == original:
            return raw
        return (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode()
    cleaned = clean_text(text, identifiers)
    return raw if cleaned == text else cleaned.encode()


def check_path(path: Path) -> None:
    if path.is_symlink() or path.is_junction():
        raise ValueError("Linked evidence needs manual review.")


def inputs(paths: Iterable[Path]) -> list[Path]:
    selected: set[Path] = set()
    live = Path(__file__).resolve().parents[1] / "artifacts"
    for path in paths:
        check_path(path)
        if path.is_dir():
            if path.resolve() == live or path.resolve().is_relative_to(live):
                raise ValueError("Export tracked evidence into a separate directory first.")
            for folder, dirs, files in os.walk(path, followlinks=False, onerror=raise_walk_error):
                for entry in (*dirs, *files):
                    check_path(Path(folder) / entry)
                if any(name.startswith(".") for name in dirs):
                    raise ValueError("Hidden directories need manual review.")
                selected.update(Path(folder) / name for name in files)
        else:
            selected.add(path)
    if not selected or any(not p.is_file() or p.suffix.lower() not in TEXT_FORMATS for p in selected):
        raise ValueError("Expected UTF-8 Markdown, JSON, CSV or text files; review other formats manually.")
    return sorted(selected)


def raise_walk_error(error: OSError) -> None:
    raise error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path, help="exported evidence directory or text files")
    parser.add_argument("--write", action="store_true", help="apply redactions after all inputs are checked")
    parser.add_argument("--identifier", action="append", default=[], help="additional literal account name")
    args = parser.parse_args()
    try:
        paths = inputs(args.paths)
        changes = {}
        for path in paths:
            cleaned = scrub(path, tuple(args.identifier))
            if path.read_bytes() != cleaned:
                changes[path] = cleaned
        if args.write:
            for path, data in changes.items():
                path.write_bytes(data)
    except (OSError, ValueError):
        parser.exit(2, "Cannot process all inputs. Check input scope, encoding, format and links.\n")
    print(f"Scanned {len(paths)} files; {len(changes)} {'changed' if args.write else 'need redaction'}.")
    return int(bool(changes) and not args.write)


if __name__ == "__main__":
    raise SystemExit(main())
