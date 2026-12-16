"""Compose owned page widgets and connect their intent signals."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from local_foundry import preview
from local_foundry.desktop_lifecycle import login_start_enabled
from local_foundry.diagnostics import log_unexpected
from local_foundry.plugins_ui import PluginPage
from local_foundry.sites_ui import SitesPage
from local_foundry.ui.adapters.assistants import Assistants
from local_foundry.ui.home_dashboard import HomeCards, HomeControls
from local_foundry.ui.views.chat import ChatPage
from local_foundry.ui.views.header import HeaderView
from local_foundry.ui.views.images import ImagesPage
from local_foundry.ui.views.memory import MemoryPage
from local_foundry.ui.views.recipes import RecipesPage
from local_foundry.ui.views.settings import SettingsPage
from local_foundry.ui.views.sidebar import SidebarView
from local_foundry.ui.views.workspace import WorkspacePage

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def _connect(window: MainWindow, view: Any, actions: dict[str, str]) -> None:
    for signal, action in actions.items():
        getattr(view, signal).connect(window.dispatcher.slot(action))


def _publish[T](window: MainWindow, view: T) -> T:
    window._bindings.publish(view)
    return view


def build_pages(window: MainWindow) -> None:
    root = QWidget()
    window.setCentralWidget(root)
    layout = QHBoxLayout(root)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    sidebar = _publish(window, SidebarView(main_home=not preview.active()))
    _connect_sidebar(window, sidebar)
    layout.addWidget(sidebar)
    content = QWidget()
    content.setObjectName("content")
    main = QVBoxLayout(content)
    main.setContentsMargins(0, 0, 0, 0)
    main.setSpacing(0)
    header = _publish(window, HeaderView())
    _connect_header(window, header)
    main.addWidget(header)
    window.pages = QStackedWidget()
    for page in _create_pages(window):
        page_layout = page.layout()
        if page_layout:
            page_layout.setContentsMargins(28, 22, 28, 22)
        window.pages.addWidget(page)
    window.sidebar_stack.addWidget(window.sites_page.detach_gallery())
    if not preview.active():
        _build_home(window, sidebar, content, main, header)
    main.addWidget(window.pages)
    layout.addWidget(content, 1)
    QShortcut("Ctrl+N", window).activated.connect(window.dispatcher.slot("new_chat"))
    QShortcut("Ctrl+K", window).activated.connect(window.dispatcher.slot("focus_search"))
    window.nav.setCurrentRow(0)


def _build_home(
    window: MainWindow, sidebar: SidebarView, content: QWidget, main: QVBoxLayout, header: HeaderView
) -> None:
    from local_foundry.ui.home_dashboard import resume_last_work

    chat = window.pages.widget(0)
    window.home_shell = (content, sidebar, chat)
    window.home_controls = HomeControls(window)
    main.addWidget(window.home_controls)
    legacy_toolbar = header.layout().itemAt(0).widget()
    window.home_cards = HomeCards(window.open_settings, lambda: resume_last_work(window))
    window.home_cards.restore_speed(window.store, window.config.model)
    chat.home_welcome.addSpacing(18)
    chat.home_welcome.addWidget(window.home_cards)

    def update_visibility():
        is_home = (
            window.pages.currentIndex() == 0 and chat.conversation_stack.currentWidget() is chat.empty_state
        )
        show_home = is_home and chat.is_home()
        window.home_controls.setVisible(show_home)
        legacy_toolbar.setVisible(not show_home)

    window.pages.currentChanged.connect(update_visibility)
    chat.conversation_stack.currentChanged.connect(update_visibility)
    chat.mode.currentTextChanged.connect(update_visibility)
    update_visibility()


def _connect_sidebar(window: MainWindow, sidebar: SidebarView) -> None:
    _connect(
        window,
        sidebar,
        {
            "new_chat_requested": "new_chat",
            "navigate_requested": "navigate",
            "workspace_requested": "show_workspace",
            "settings_toggled": "toggle_settings",
            "search_changed": "refresh_history",
            "conversation_requested": "open_conversation",
            "history_menu_requested": "history_menu",
        },
    )


def _connect_header(window: MainWindow, header: HeaderView) -> None:
    _connect(
        window,
        header,
        {
            "delete_requested": "delete_chat",
            "stop_requested": "stop_task",
            "retry_requested": "retry_last_message",
            "phone_requested": "show_phone_setup",
            "unload_requested": "unload",
            "settings_requested": "open_settings",
            "quit_requested": "quit_application",
            "restart_requested": "request_update_restart",
        },
    )


def _create_pages(window: MainWindow) -> tuple[QWidget, ...]:
    chat = _publish(window, ChatPage(window.config))
    workspace = _publish(window, WorkspacePage())
    images = _publish(window, ImagesPage())
    memory = _publish(window, MemoryPage())
    recipes = _publish(window, RecipesPage())
    window.plugins_page = PluginPage(window.plugins, window.start_job)
    window.plugins_page.context_ready.connect(window.attach_plugin_context)
    settings = _settings(window)
    window.sites_page = _sites(window)
    window.assistants = Assistants(window)
    _connect_features(window, chat, workspace, images, memory, recipes)
    return (
        chat,
        workspace,
        images,
        memory,
        recipes,
        window.plugins_page,
        settings,
        window.sites_page,
        window.assistants.page,
    )


def _connect_features(
    window: MainWindow,
    chat: ChatPage,
    workspace: WorkspacePage,
    images: ImagesPage,
    memory: MemoryPage,
    recipes: RecipesPage,
) -> None:
    _connect(
        window,
        chat,
        {
            "send_requested": "send_desktop",
            "suggestion_requested": "use_suggestion",
            "followup_requested": "study_followup",
            "preferences_requested": "edit_answer_preferences",
            "result_requested": "open_work_result",
            "model_changed": "select_model",
            "mode_changed": "sync_chat_mode",
            "refresh_models_requested": "refresh_models",
        },
    )
    _connect(
        window,
        workspace,
        {
            "build_requested": "build_from_workspace",
            "diagram_requested": "diagram",
            "preview_requested": "open_preview",
        },
    )
    _connect(window, images, {"generate_requested": "make_image"})
    _connect(
        window,
        memory,
        {
            "add_requested": "add_memory",
            "edit_requested": "edit_memory",
            "delete_requested": "delete_memory",
        },
    )
    _connect(window, recipes, {"save_requested": "save_recipe", "run_requested": "run_recipe"})


def _settings(window: MainWindow) -> SettingsPage:
    snapshot = {
        key: window.store.setting(key, default)
        for key, default in (
            ("theme", "dark"),
            ("background_enabled", True),
            ("explanation_style", "guided"),
        )
    }
    login_enabled = not preview.active() and login_start_enabled()
    page = _publish(window, SettingsPage(window.config, snapshot, login_enabled))
    _connect(
        window,
        page,
        {
            "theme_changed": "change_theme",
            "accent_requested": "choose_accent",
            "preferences_requested": "edit_answer_preferences",
            "phone_requested": "show_phone_setup",
            "apps_requested": "open_plugins",
            "backup_requested": "backup_chats",
            "restore_requested": "restore_chats",
            "export_requested": "export_chats",
            "background_changed": "change_background",
            "login_changed": "change_login_start",
            "health_requested": "check_health",
            "readiness_requested": "check_website_readiness",
            "quit_requested": "quit_application",
            "recovery_quit_requested": "quit_without_saving",
            "save_requested": "save_settings",
            "runtime_requested": "choose_tools_runtime",
            "install_requested": "install_update",
            "rollback_requested": "rollback_update",
            "network_requested": "network_get",
            "settings_requested": "open_settings",
        },
    )
    return page


def _sites(window: MainWindow) -> SitesPage:
    page = SitesPage()
    for row in window.store.rows("SELECT key,value FROM settings WHERE key LIKE 'sites_draft:%'"):
        try:
            value = json.loads(row["value"])
            if isinstance(value, str):
                page.set_draft(row["key"].removeprefix("sites_draft:"), value)
        except (ValueError, TypeError, RecursionError) as error:
            log_unexpected("sites.draft.decode", error)
    title = window.store.setting("sites_new_title", "")
    if isinstance(title, str):
        page.name.setText(title)
    page.draft_changed.connect(
        lambda identifier, text: window.queue_sites_setting("sites_draft:" + identifier, text)
    )
    page.name.textChanged.connect(lambda text: window.queue_sites_setting("sites_new_title", text))
    _connect(
        window,
        page,
        {
            "create_requested": "create_site",
            "revise_requested": "revise_site",
            "open_requested": "open_site",
            "preview_requested": "preview_site",
            "export_requested": "export_site",
            "restore_requested": "restore_site",
            "stop_requested": "stop_task",
            "retry_connection_requested": "retry_site_connection",
            "setup_tools_requested": "setup_website_tools",
            "retry_checks_requested": "retry_site_checks",
            "recover_request_requested": "recover_site_request",
        },
    )
    page.viewport_changed.connect(lambda _width: window.refresh_site_image())
    page.version_picker.currentIndexChanged.connect(lambda _index: window.refresh_site_image())
    return page
