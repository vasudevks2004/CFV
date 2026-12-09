"""Audit schema is closed and files remain bounded, even for hostile inputs."""

import json
import logging
from logging import LogRecord

from local_foundry.phone_log import LOG_BACKUPS, LOG_BYTES, PhoneLog


def test_audit_is_json_metadata_only_and_rotates_locally(tmp_path, monkeypatch):
    import local_foundry.phone_log as module

    monkeypatch.setattr(module, "LOG_BYTES", 1024)
    audit = PhoneLog(tmp_path)
    audit.open()
    for _ in range(250):
        audit.record("auth_failed", 401, 5)
    audit.close()
    files = list(tmp_path.glob("phone-bridge.jsonl*"))
    assert len(files) == LOG_BACKUPS + 1
    for path in files:
        assert path.stat().st_size <= 1024
        for line in path.read_text(encoding="utf-8").splitlines():
            assert json.loads(line) == {"event": "auth_failed", "status": 401, "count": 5}
    assert LOG_BYTES == 256 * 1024


def test_untrusted_event_text_and_numeric_fields_cannot_escape_schema(tmp_path):
    audit = PhoneLog(tmp_path)
    audit.open()
    audit.record("Bearer private-token\n192.168.1.2 /v1/chat secret-body", 1000, -1)
    audit.record("tls_error", True, 10**30)
    audit.close()
    rows = [json.loads(row) for row in (tmp_path / "phone-bridge.jsonl").read_text().splitlines()]
    assert rows == [
        {"event": "invalid_event", "status": 0, "count": 0},
        {"event": "tls_error", "status": 0, "count": 1000000},
    ]


def test_disk_failure_never_formats_the_exception_or_record(tmp_path, caplog, capsys):
    audit = PhoneLog(tmp_path)
    audit.open()
    handler = audit._logger.handlers[0]
    with caplog.at_level(logging.DEBUG, logger="naadan.ai.diagnostics"):
        try:
            raise OSError("secret body token header must not print")
        except OSError:
            handler.handleError(LogRecord("test", 40, "", 0, "secret body", (), None))
    audit.close()
    output = capsys.readouterr()
    assert "secret body" not in caplog.text
    assert "secret body" not in output.err + output.out
    assert "event=phone.audit_unavailable error_type=OSError" in caplog.text
