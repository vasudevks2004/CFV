"""LocalMind Work and Sites render real application records in the sealed UI."""
from pathlib import Path

from PySide6.QtWidgets import QApplication

from local_foundry.ui.exact_desktop_shell import enable_exact_desktop
from local_foundry.ui.exact_work_results import write_pdf
from tests.test_exact_usability_clicks import _click, _js, _wait_board

pytest_plugins = ("tests.test_sites_window",)


def _setup_work(window):
    ident = window.store.conversation("A real test task")
    window.store.message(ident, "user", "Make a useful plan")
    window.store.message(ident, "assistant", "A useful answer")
    window.refresh_history()
    window.open_conversation(window.history.item(0))
    folder = window.config.project_root / "work" / "proof"
    folder.mkdir(parents=True)
    result = folder / "result.md"
    content = "# A real draft\\n\\nThis is from Naadan. <b>Plain text</b>."
    result.write_text(content, encoding="utf-8")
    window.remember_work_result(str(result))
    window.store.set_setting(f"work_steps:{ident}", {
        "state": "finished",
        "steps": [{"title": "Outline checked", "state": "finished"},
                  {"title": "Draft ready", "state": "finished"}],
    })
    window.mode.setCurrentIndex(1)
    return content


def test_work_panels_buttons_and_pdf_use_real_result(desktop, qtbot, tmp_path, monkeypatch):
    window = desktop()
    content = _setup_work(window)
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "chat")
    _click(qtbot, shell, 'nav [data-naadan-action="work"]')
    _wait_board(qtbot, shell, "work")
    for theme in ("light", "dark"):
        window.change_theme(theme)
        qtbot.waitUntil(lambda: shell.view.loaded_key == f"work-{theme}", timeout=6000)
        _wait_board(qtbot, shell, "work")
        assert _js(qtbot, shell, 'document.querySelectorAll(".pg > .pnl").length') == 2
        assert _js(qtbot, shell, 'document.querySelectorAll(".st .ck.done").length') == 2
        assert _js(qtbot, shell, 'document.querySelector(".pg > .pnl:last-child").innerText.includes("<b>Plain text</b>")')
    _click(qtbot, shell, '[data-naadan-action="workspace-copy-result"]')
    qtbot.waitUntil(lambda: QApplication.clipboard().text() == content, timeout=4000)
    target = tmp_path / "test-draft.pdf"
    monkeypatch.setattr("local_foundry.ui.exact_work_results.QFileDialog.getSaveFileName",
                        lambda *_args: (str(target), "PDF files (*.pdf)"))
    _click(qtbot, shell, '[data-naadan-action="workspace-export-result"]')
    qtbot.waitUntil(target.is_file, timeout=6000)
    assert target.read_bytes().startswith(b"%PDF-")
    reference = target.read_bytes()
    try:
        write_pdf("Wrong draft.", Path(target))
    except ValueError:
        pass
    else:
        raise AssertionError("An existing PDF was overwritten")
    assert target.read_bytes() == reference


def test_sites_real_card_and_add_tile(desktop, qtbot):
    window = desktop()
    record = window.mobile.sites.library.create_site("A <b>real</b> test site", "A scratch QA site")
    shell = enable_exact_desktop(window)
    window.nav.setCurrentRow(7)
    _wait_board(qtbot, shell, "sites")
    for theme in ("light", "dark"):
        window.change_theme(theme)
        qtbot.waitUntil(lambda: shell.view.loaded_key == f"sites-{theme}", timeout=6000)
        _wait_board(qtbot, shell, "sites")
        assert _js(qtbot, shell, 'document.querySelectorAll(".pg > .scard").length') == 1
        assert _js(qtbot, shell, 'document.querySelector(".scard").innerText.includes("<b>real</b>")')
        assert _js(qtbot, shell, 'document.querySelectorAll(".pg [data-naadan-action=workspace-new-site]").length') == 1
    _click(qtbot, shell, '.pg [data-naadan-action="workspace-site"]')
    qtbot.waitUntil(lambda: _js(qtbot, shell, 'Boolean(document.querySelector("[data-naadan-sites-editor]"))'))
    assert shell.stack.currentWidget() is shell.view
    assert window.sites_page.site_id == record["id"]
    _click(qtbot, shell, '[data-naadan-action="workspace-sites-back"]')
    qtbot.waitUntil(lambda: _js(qtbot, shell, '!!document.querySelector(".pg .scard").getClientRects().length'))
