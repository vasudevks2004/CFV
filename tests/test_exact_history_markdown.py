"""Exercise history and Markdown through the regular sealed Windows app."""

from local_foundry.ui.exact_desktop_shell import enable_exact_desktop
from tests.test_exact_usability_clicks import _click, _js, _wait_board

pytest_plugins = ("tests.test_sites_window",)


def test_old_chat_uses_one_renderer_and_has_native_fallback(qtbot, desktop, monkeypatch):
    window = desktop()
    old = window.store.conversation("Old saved chat")
    for idx in range(45):
        window.store.message(old, "assistant", f"**Stored {idx}**")
    window.store.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", (f"work_steps:{old}", "legacy invalid metadata")
    )
    window.store.set_setting(f"work_result:{old}", "work/missing/result.md")
    recent = window.store.conversation("A different saved chat")
    new_message = window.store.message(recent, "assistant", " **Other saved chat**")
    window.refresh_history()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")

    def no_duplicate(_self, *_args, **_kwargs):
        raise AssertionError("Opening in WebEngine must not instantiate a hidden native transcript")

    import local_foundry.chat_widgets as widgets

    with monkeypatch.context() as patch:
        patch.setattr(widgets.ChatMessage, "__init__", no_duplicate)
        _click(qtbot, shell, f'aside [data-naadan-value="{old}"]')
        _wait_board(qtbot, shell, "chat")
        assert window.conversation_id == old
        assert _js(qtbot, shell, 'document.querySelectorAll("[data-naadan-message-id] strong").length') == 45
        assert window._exact_native_history_pending
        _click(qtbot, shell, f'aside [data-naadan-value="{recent}"]')
        _wait_board(qtbot, shell, "chat")
        assert window.conversation_id == recent
        assert _js(qtbot, shell, f'!!document.querySelector("[data-naadan-message-id=\\"{new_message}\\"]")')
        _click(qtbot, shell, f'aside [data-naadan-value="{old}"]')
        _wait_board(qtbot, shell, "chat")
        assert window.conversation_id == old

    shell._renderer_stopped()
    assert shell.stack.currentWidget() is shell.native
    assert not window._exact_native_history_pending
    assert window.messages_layout.count() == 30
    assert len(window.store.messages(old)) == 45
    assert window.store.messages(old)[0]["content"] == "**Stored 0**"


def test_markdown_in_chat_and_dot_without_interpreting_html(qtbot, desktop):
    from datetime import UTC, datetime

    window = desktop()
    record = window.store.conversation("Markdown QA")
    text = "## Result\n\n**Bold**, *italic*, and [link](https://example.invalid/)\n\n" \
        "- One\n- Two\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n<img src='https://example.invalid/x'>"
    window.store.message(record, "assistant", text)
    window.assistants.context.append("assistant", text, datetime.now(UTC))
    window.refresh_history()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    _click(qtbot, shell, f'aside [data-naadan-value="{record}"]')
    _wait_board(qtbot, shell, "chat")
    good = '''(() => {
        const reply = document.querySelector('main .naadan-markdown');
        return !!reply && reply.querySelector('h2').textContent === 'Result'
            && reply.querySelector('strong').textContent === 'Bold'
            && reply.querySelectorAll('li').length === 2
            && reply.querySelectorAll('td').length === 2
            && !reply.querySelector('a,img,script') && reply.innerText.includes('<img');
    })()'''
    assert _js(qtbot, shell, good)
    _click(qtbot, shell, 'nav [data-naadan-action="dot"]')
    _wait_board(qtbot, shell, "dot")
    assert _js(qtbot, shell, good)
