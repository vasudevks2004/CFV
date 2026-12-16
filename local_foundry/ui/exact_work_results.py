"""Display and export only the current, validated local Work result."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PySide6.QtGui import QFont, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QApplication, QFileDialog

from local_foundry.security import PolicyError

_READ_LIMIT = 256_000
_PREVIEW_LIMIT = 10_000


def _saved_path(window) -> Path:
    if not window._work_result_path:
        raise ValueError("No finished draft is saved.")
    # Enforce the same domain policy even when a path was previously recorded.
    path, _ = window.work_results.validate(str(window._work_result_path))
    return path


def _bounded_text(path: Path) -> str:
    with path.open("rb") as source:
        contents = source.read(_READ_LIMIT + 1)
    if len(contents) > _READ_LIMIT:
        raise ValueError("The saved draft is too large to copy or export here.")
    return contents.decode("utf-8")


def result_state(window) -> dict:
    empty = {"result": "", "preview": "", "can_copy": False, "can_export": False}
    try:
        path = _saved_path(window)
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        cached = getattr(window, "_exact_result_cache", None)
        if cached and cached[0] == key:
            return cached[1]
        if stat.st_size > _READ_LIMIT:
            data = {**empty, "result": path.name}
        else:
            content = _bounded_text(path)
            data = {
                "result": path.name,
                "preview": content[:_PREVIEW_LIMIT],
                "preview_limited": len(content) > _PREVIEW_LIMIT,
                "can_copy": bool(content),
                "can_export": bool(content),
            }
        window._exact_result_cache = (key, data)
        return data
    except (OSError, ValueError, PolicyError):
        window._exact_result_cache = None
        return empty


def write_pdf(text: str, target: Path) -> None:
    """Publish a local plain-text PDF without overwriting an existing file."""
    if target.suffix.lower() != ".pdf" or target.exists() or target.is_symlink():
        raise ValueError("Choose a new .pdf file. Existing files are kept unchanged.")
    fd, name = tempfile.mkstemp(prefix=".naadan-draft-", suffix=".pdf", dir=target.parent)
    os.close(fd)
    temp = Path(name)
    try:
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(temp))
        document = QTextDocument()
        document.setDefaultFont(QFont("Segoe UI", 11))
        document.setPlainText(text)
        document.print_(printer)
        with temp.open("rb") as result:
            if result.read(5) != b"%PDF-":
                raise OSError("The PDF could not be written.")
        if os.name == "nt":
            temp.rename(target)
        else:
            os.link(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def result_action(window, action: str) -> bool:
    if action not in {"workspace-copy-result", "workspace-export-result"}:
        return False
    try:
        source = _saved_path(window)
        text = _bounded_text(source)
        if not text:
            raise ValueError("There is no draft text to copy or export.")
        if action == "workspace-copy-result":
            QApplication.clipboard().setText(text)
            window.statusBar().showMessage("Draft copied.", 3000)
        else:
            filename, _ = QFileDialog.getSaveFileName(
                window, "Export Work draft as PDF", "Naadan work draft.pdf", "PDF files (*.pdf)"
            )
            if filename:
                target = Path(filename)
                if not target.suffix:
                    target = target.with_suffix(".pdf")
                write_pdf(text, target)
                window.statusBar().showMessage("Draft exported as PDF.", 4500)
    except (OSError, ValueError, PolicyError) as exc:
        window.statusBar().showMessage(str(exc), 6500)
    return True
