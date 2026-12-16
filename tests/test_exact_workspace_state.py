from types import SimpleNamespace as NS
from unittest.mock import Mock

from local_foundry.ui.exact_workspace_state import workspace_intent, workspace_paint_script, workspace_state


def test_sites_gallery_exposes_only_public_editor_metadata():
    library = NS(list_sites=lambda: [{"id": "known", "title": "My local site", "private": "not exposed"}])
    window = NS(mobile=NS(sites=NS(library=library)), open_site=Mock(), is_busy=lambda: False)
    show = Mock()
    assert workspace_state(window, "sites") == {
        "busy": False,
        "items": [{"id": "known", "title": "My local site", "status": "", "updated_at": "", "current_version_id": ""}],
    }
    assert not workspace_intent(window, "sites", "workspace-site", "../unknown", show_native=show)
    assert not workspace_intent(window, "sites", "workspace-dot-send", "unrelated", show_native=show)
    assert not workspace_intent(window, "sites", "workspace-site", "known", show_native=show)
    show.assert_not_called()
    window.open_site.assert_not_called()


def test_dot_submits_through_native_controller_only():
    entry = NS(title="A reminder", missed=True)
    composer = NS(setPlainText=Mock(), toPlainText=lambda: "")
    page = NS(composer=composer, transcript=NS(assistant_name="jarvis"), notice=NS(text=lambda: ""))
    controller = NS(
        inbox=NS(history=lambda: [entry], reminders=lambda: []),
        context=NS(messages=lambda: [NS(role="user", text="Hello"), NS(role="system", text="private")]),
        ready=True,
        pending=None,
        partial="Streaming",
        page=page,
        submit_desktop=Mock(),
    )
    window = NS(assistants=controller, is_busy=lambda: False)
    show = Mock()
    state = workspace_state(window, "dot")
    assert state["items"] == [{"title": "A reminder", "status": "Missed"}]
    assert state["name"] == "jarvis"
    assert state["messages"] == [
        {"role": "user", "text": "Hello"},
        {"role": "assistant", "text": "Streaming", "streaming": True},
    ]
    assert "A reminder" in workspace_paint_script("dot", state)
    assert not workspace_intent(window, "dot", "workspace-dot-send", "Hello", show_native=show)
    controller.partial = None
    assert not workspace_intent(window, "dot", "workspace-dot-send", " ", show_native=show)
    assert workspace_intent(window, "dot", "workspace-dot-send", "Hello", show_native=show)
    composer.setPlainText.assert_called_once_with("Hello")
    controller.submit_desktop.assert_called_once()
    show.assert_not_called()
    assert workspace_state(window, "dot")["submitted"] == ("Hello", 1)


def test_workspace_create_actions_respect_draft_save_and_busy():
    show = Mock()
    window = NS(
        is_busy=Mock(return_value=False),
        save_sites_drafts=Mock(return_value=False),
        save_current_draft=Mock(return_value=False),
        sites_page=NS(new_site=Mock()),
        new_chat=Mock(),
        mode=NS(setCurrentIndex=Mock()),
        composer=NS(setFocus=Mock()),
    )
    assert not workspace_intent(window, "sites", "workspace-new-site", "", show_native=show)
    assert not workspace_intent(window, "work", "workspace-new-task", "", show_native=show)
    show.assert_not_called()
    window.new_chat.assert_not_called()
    window.save_sites_drafts.return_value = True
    window.save_current_draft.return_value = True
    assert not workspace_intent(window, "sites", "workspace-new-site", "", show_native=show)
    assert workspace_intent(window, "work", "workspace-new-task", "", show_native=show)
    window.sites_page.new_site.assert_not_called()
    window.new_chat.assert_called_once_with()
    window.mode.setCurrentIndex.assert_called_once_with(1)
    show.assert_not_called()
    window.is_busy.return_value = True
    assert not workspace_intent(window, "sites", "workspace-new-site", "", show_native=show)
    assert not workspace_intent(window, "work", "workspace-new-task", "", show_native=show)
