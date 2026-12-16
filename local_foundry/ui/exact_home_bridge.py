"""Narrow, authored interaction bridge for the sealed local Home renderer."""

import json
import re
import sqlite3
from collections.abc import Callable

from PySide6.QtCore import QFile, QIODevice, QObject, Qt, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineScript
from PySide6.QtWidgets import QListWidgetItem

from local_foundry.ui.exact_chat_actions import CHAT_ACTIONS
from local_foundry.ui.exact_sites_editor import MAX_EDITOR_EVENT
from local_foundry.ui.exact_work_board import quiet_busy

_WORLD = QWebEngineScript.ScriptWorldId.ApplicationWorld.value
_MAX_PROMPT = 16000
_MAX_MODEL_NAME = 128
_WORKSPACE_ACTION = re.compile(r"workspace-[a-z0-9-]{1,24}", re.ASCII)
_NATIVE_NAV = {"new-chat", "history", "chat", "work", "sites", "dot", "settings"}
_HISTORY_IDS = re.compile(r"[1-9][0-9]{0,15}", re.ASCII)
_SCRIPT = r"""(() => {
    'use strict';
    if (!globalThis.qt || document.documentElement.dataset.naadanBridge) return;
    document.documentElement.dataset.naadanBridge = 'active';

    const prompt = () => document.querySelector(
        '[data-naadan-prompt],textarea[aria-label="Prompt"],input[aria-label="Prompt"],input[aria-label="Message"]'
    );
    const historyRoot = document.querySelector('[data-naadan-history]') ||
        [...document.querySelectorAll('aside.side .lbl')].find(x => x.textContent.trim() === 'Today')
            ?.parentElement?.parentElement;
    const searchBox = document.querySelector('[data-naadan-search],input[aria-label="Search chats"]');
    const modelButton = document.querySelector('button.sel');
    const side = document.querySelector('[data-naadan-sidebar],aside.side');
    const collapseButton = side?.querySelector('[aria-label="Collapse sidebar"]');
    const searchPanel = searchBox?.parentElement;
    const searchIcon = searchPanel?.querySelector('svg');
    let searchToggle;
    if (searchPanel && searchIcon && collapseButton) {
        const group = document.createElement('div');
        group.style.cssText = 'display:flex;align-items:center;gap:2px;flex:none';
        collapseButton.before(group);
        searchToggle = document.createElement('button');
        searchToggle.type = 'button';
        searchToggle.className = 'ibtn';
        searchToggle.dataset.naadanSearchToggle = '';
        searchToggle.setAttribute('aria-label', 'Search chats');
        searchToggle.setAttribute('aria-keyshortcuts', 'Control+K Meta+K');
        searchPanel.id = 'naadan-sidebar-search';
        searchPanel.dataset.naadanSearchPanel = '';
        searchToggle.setAttribute('aria-controls', searchPanel.id);
        searchToggle.setAttribute('aria-expanded', 'false');
        searchToggle.title = 'Search chats (Ctrl+K)';
        const icon = searchIcon.cloneNode(true);
        icon.removeAttribute('style');
        searchToggle.append(icon);
        group.append(collapseButton, searchToggle);
        searchPanel.hidden = true;
    }

    const top = document.querySelector('.top');
    const status = top?.querySelector('.pill');
    const promptBox = prompt()?.parentElement;
    const home = document.querySelector('main .center');
    const cardsBox = home?.querySelector('.card')?.parentElement;
    const chipRow = home?.querySelector('.chip')?.parentElement;
    const commandBox = document.querySelector('input[aria-label="Command"]')?.parentElement;
    for (const [node, mark] of [[promptBox,'prompt-box'],[cardsBox,'cards'],[chipRow,'chips'],
        [commandBox,'command-box']]) {
        if (node) node.setAttribute('data-naadan-' + mark, '');
    }
    let statusText;
    if (status) {
        statusText = [...status.childNodes].find(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim());
        if (!statusText) { statusText = document.createTextNode(''); status.append(statusText); }
        status.setAttribute('role', 'status');
    }
    const setup = (node, action) => {
        if (!node) return;
        node.dataset.naadanAction = action;
        if (!node.matches('button,input,select,textarea')) {
            node.tabIndex = 0;
            node.setAttribute('role', 'button');
        }
    };
    setup(side?.querySelector(':scope > button:first-of-type'), 'new-chat');
    setup(modelButton, 'model-menu');
    const assistantLabel = side?.querySelector('nav[aria-label="Workspace"] .it:last-child > span');
    const message = document.querySelector('input[aria-label="Message"]');
    if (message) {
        const tools = message.parentElement.querySelector('button[aria-label="Attach file"]')?.parentElement;
        if (tools) {
            const segments = document.createElement('div');
            segments.style.cssText = 'display:flex;align-items:center;border-radius:10px;'
                + 'background:var(--side);border:1px solid var(--bd);padding:2px';
            for (const label of ['Chat','Code']) {
                const button = document.createElement('button');
                button.type = 'button';
                button.textContent = label;
                button.style.cssText = 'border:0;border-radius:8px;padding:5px 10px;cursor:pointer';
                setup(button, 'mode-' + label.toLowerCase());
                segments.append(button);
            }
            tools.append(segments);
        }
    }
    for (const node of document.querySelectorAll('nav[aria-label="Workspace"] .it')) {
        const label = node.querySelector('span');
        const action = label?.textContent.trim().toLowerCase();
        if (action === 'chat') node.remove();
        else if (['work', 'sites', 'dot'].includes(action)) {
            setup(node, action);
            if (action === 'dot') label.classList.add('naadan-assistant-label');
        }
    }
    for (const node of document.querySelectorAll('main button')) {
        const label = node.textContent.trim();
        if (label === 'Chat' || label === 'Code') {
            setup(node, label === 'Chat' ? 'mode-chat' : 'mode-code');
            node.setAttribute('aria-label', label);
        }
    }
    if (historyRoot) {
        historyRoot.style.maxHeight = '260px';
        historyRoot.style.overflowY = 'auto';
    }
    const templatePrompts = [
        'Explain this codebase. Ask me for the relevant files: ',
        'Help me write a Python script that ',
        'Summarize this PDF excerpt. I will paste the text here: ',
        'Help me debug this error. Here is the trace and relevant code: ',
    ];
    document.querySelectorAll('.center .chip').forEach((node, index) => {
        if (!templatePrompts[index]) return;
        setup(node, 'suggestion');
        node.dataset.naadanValue = templatePrompts[index];
        if (index === 2) {
            const label = [...node.childNodes].reverse().find(n => n.nodeType === Node.TEXT_NODE);
            if (label) label.textContent = 'Summarize pasted text';
            else node.querySelector('span')?.replaceChildren('Summarize pasted text');
        }
    });
    const unsupported = document.querySelector('[aria-label="Attach file"]');
    if (unsupported) {
        // The regular composer has no attachment workflow. Do not show a dead control.
        unsupported.remove();
    }

    const textOf = node => node ? (typeof node.value === 'string' ? node.value : node.textContent) : '';
    const fill = (node, value) => {
        if (!node || textOf(node) === value || document.activeElement === node) return;
        if (typeof node.value === 'string') node.value = value;
        else node.textContent = value;
    };
    const labels = new Map([
        ['send', 'send'], ['new chat', 'new-chat'], ['settings', 'settings'],
        ['voice input', 'call'], ['call', 'call'], ['start a call', 'call'],
        ['light mode', 'theme'], ['dark mode', 'theme'],
        ['switch to light mode', 'theme'], ['switch to dark mode', 'theme'],
        ['collapse sidebar', 'collapse'], ['expand sidebar', 'collapse']
    ]);

    function actionFor(node) {
        if (node.dataset.naadanAction) return node.dataset.naadanAction;
        const name = (node.getAttribute('aria-label') || node.textContent || '').trim().toLowerCase();
        return labels.get(name) || '';
    }
    function historyNode(entry) {
        const control = document.createElement('button');
        control.type = 'button';
        control.className = 'it';
        control.style.cssText = 'display:flex;width:100%;text-align:left;border:0;background:none;';
        control.dataset.naadanAction = 'history';
        control.dataset.naadanValue = String(entry.id);
        control.textContent = entry.title;
        return control;
    }

    new QWebChannel(qt.webChannelTransport, function (channel) {
        const bridge = channel.objects.naadanHome;
        let current = {};
        let saveTimer;
        let siteTimer;
        let workTimer;
        const workForm = () => {
            const root = document.querySelector('[data-naadan-work-identity]');
            const input = root?.querySelector('[data-naadan-work-prompt]');
            return input ? JSON.stringify({
                identity: root.dataset.naadanWorkIdentity, prompt: input.value
            }) : '';
        };
        const siteForm = () => {
            const root = document.querySelector('[data-naadan-sites-identity]');
            if (!root) return '';
            return JSON.stringify({
                identity: root.dataset.naadanSitesIdentity,
                name: root.querySelector('[data-naadan-site-name]')?.value || '',
                prompt: root.querySelector('[data-naadan-site-prompt]')?.value || '',
            });
        };
        let acknowledgedSend = 0;
        let menu;
        const closeModelMenu = () => { menu?.remove(); menu = null; };
        const modelStyles = document.createElement('style');
        modelStyles.textContent = `
            .naadan-model-menu {
                --nm-bg:#fff; --nm-ink:#121512; --nm-edge:#9da697;
                --nm-hover:#edf3e8; --nm-selected:#e6efdb; --nm-focus:#386400;
                position:fixed;z-index:9999;display:grid;gap:3px;padding:6px;
                max-width:calc(100vw - 16px);max-height:260px;overflow:auto;
                border:1px solid var(--nm-edge);border-radius:12px;
                background:var(--nm-bg);color:var(--nm-ink);
                box-shadow:0 9px 24px #12151240;
            }
            .naadan-model-menu[data-theme="dark"] {
                --nm-bg:#1a1d19; --nm-ink:#f1f4ec; --nm-edge:#626f5d;
                --nm-hover:#30392d; --nm-selected:#304221; --nm-focus:#a3d63f;
            }
            .naadan-model-menu > button.naadan-model-option {
                appearance:none;min-height:34px;max-width:100%;padding:6px 10px;
                overflow:hidden;text-overflow:ellipsis;white-space:nowrap;text-align:left;
                border:1px solid transparent;border-radius:7px;background:var(--nm-bg);
                color:var(--nm-ink);cursor:pointer;font:500 12px 'JetBrains Mono',monospace;
            }
            .naadan-model-menu > button.naadan-model-option:hover {background:var(--nm-hover)}
            .naadan-model-menu > button.naadan-model-option[aria-checked="true"] {
                border-color:var(--nm-focus);background:var(--nm-selected);
            }
            .naadan-model-menu > button.naadan-model-option:focus-visible {
                outline:2px solid var(--nm-focus);outline-offset:-2px;
            }`;
        document.head.appendChild(modelStyles);
        const usability = document.createElement('style');
        usability.textContent = `
            .lm { --focus-ring:var(--ai) }
            .lm button:focus-visible,.lm [role=button]:focus-visible,.lm input:focus-visible {
              outline:2px solid var(--focus-ring);outline-offset:2px
            }
            .lm .top .pill[data-unavailable] {background:var(--side);color:var(--tx)}
            .lm .top .pill[data-unavailable] i {background:var(--mu)}
            .lm [data-naadan-search-panel][hidden] {display:none!important}
            .lm [data-naadan-search-toggle] {position:relative;flex:none;color:var(--mu)}
            .lm [data-naadan-search-toggle]:hover,
            .lm [data-naadan-search-toggle][aria-expanded=true] {color:var(--tx);background:var(--card)}
            .lm [data-naadan-search-toggle][data-filtered]::after {
              content:'';position:absolute;inset:3px 3px auto auto;width:5px;height:5px;
              background:var(--ai);border-radius:50%;pointer-events:none
            }
            .lm .top [data-naadan-unfold] {flex:none;margin-inline-end:10px}
            .lm .top .sel {max-width:47%;min-width:0;white-space:nowrap}
            .lm .top .sel .mono {white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
            .lm .naadan-assistant-label {
              min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap
            }
            .lm nav .it[data-naadan-action=dot] .tag {flex:none}
            .lm [data-naadan-history] {scrollbar-width:thin;scrollbar-color:var(--mu) var(--side)}
            .lm [data-naadan-prompt-box],.lm [data-naadan-command-box],
            .lm [data-naadan-cards],.lm [data-naadan-chips] {max-width:100%;box-sizing:border-box}
            .lm [data-naadan-chips] {flex-wrap:wrap;justify-content:center}
            .lm [data-naadan-cards] > * {min-width:0}
            .lm [data-naadan-cards] .mono {overflow-wrap:anywhere}
            .lm [data-naadan-model-settings] {color:var(--ai);cursor:pointer}
            .lm [data-naadan-model-settings]:hover {text-decoration:underline}
            .lm .main .pg {min-width:0}
            @media (max-width:1250px),(max-height:800px) {
              .lm .side {width:226px}
              .lm .main .top {padding-inline:20px}
              .lm .main .center {min-height:0;overflow:auto;justify-content:safe center;padding:20px 24px}
              .lm .main .pg {padding-inline:24px}
              .lm [data-naadan-cards] {grid-template-columns:repeat(3,minmax(0,1fr))!important}
              .lm [data-naadan-cards] > .card {height:auto;min-height:164px;padding:14px}
              .lm .main .pg .pnl {max-width:100%;overflow:auto}
              .lm .main .pg > :first-child:not(.pnl) {min-width:0}
              .lm .main .pg > .pnl:first-child {width:min(40%,340px)!important}
              .lm .main .pg > .pnl:last-child:not(:first-child) {max-width:46%}
              .lm [data-naadan-command-box] {width:min(560px,100%)!important}
            }
            @media (max-width:1040px) {
              .lm .side {width:198px;gap:10px;padding-inline:10px}
              .lm .main .center h1 {font-size:clamp(28px,4.2vw,46px)!important;line-height:1.15!important}
              .lm .main .center {padding-inline:14px}
              .lm .main .pg {padding-inline:16px;gap:14px;overflow:auto}
              .lm .main .pg > .pnl:last-child:not(:first-child) {max-width:42%;padding:14px}
              .lm .main [data-naadan-cards] {gap:8px}
              .lm .main .top {padding-inline:14px}
              .lm .main .top .pill {font-size:12px;padding-inline:8px}
            }
        `;
        document.head.appendChild(usability);
        function setSidebar(open, focus = false) {
            if (!side || !top) return;
            side.toggleAttribute('data-naadan-collapsed', !open);
            side.style.display = open ? '' : 'none';
            const reopen = top.querySelector('[data-naadan-unfold]');
            if (!open && !reopen) {
                const trigger = document.createElement('button');
                trigger.className = 'ibtn';
                trigger.type = 'button';
                trigger.dataset.naadanAction = 'collapse';
                trigger.dataset.naadanUnfold = '';
                trigger.setAttribute('aria-label', 'Expand sidebar');
                trigger.title = 'Expand sidebar (Ctrl+K to search)';
                trigger.setAttribute('aria-expanded', 'false');
                const icon = side.querySelector('[aria-label="Collapse sidebar"] svg');
                if (icon) trigger.append(icon.cloneNode(true));
                else trigger.textContent = '◧';
                top.prepend(trigger);
                if (focus) trigger.focus();
            } else if (open) {
                reopen?.remove();
            }
            collapseButton?.setAttribute('aria-expanded', String(open));
        }
        const refreshSearchLabel = () => {
            if (!searchToggle) return;
            const filtered = Boolean(textOf(searchBox).trim());
            const label = filtered ? 'Search chats (filter active)' : 'Search chats';
            searchToggle.toggleAttribute('data-filtered', filtered);
            searchToggle.setAttribute('aria-label', label);
            searchToggle.title = label + ' (Ctrl+K)';
        };
        const setSearchOpen = (open, restoreFocus = false) => {
            if (!searchToggle || !searchPanel) return;
            searchPanel.hidden = !open;
            searchToggle.setAttribute('aria-expanded', String(open));
            if (!open && restoreFocus) searchToggle.focus();
        };
        const focusHistorySearch = () => {
            setSidebar(true);
            bridge.action('sidebar', 'open');
            setSearchOpen(true);
            searchBox?.focus();
        };
        searchToggle?.addEventListener('click', event => {
            if (!event.isTrusted) return;
            if (searchPanel.hidden) focusHistorySearch();
            else setSearchOpen(false, true);
        });
        // Only the native Ctrl+K action or a trusted key event can invoke this.
        globalThis.naadanFocusHistorySearch = focusHistorySearch;
        function openModelMenu() {
            if (!modelButton || menu) { closeModelMenu(); return; }
            const names = current.models || [];
            if (!names.length) return;
            const bounds = modelButton.getBoundingClientRect();
            menu = document.createElement('div');
            menu.className = 'naadan-model-menu';
            menu.dataset.theme = current.theme === 'dark' ? 'dark' : 'light';
            menu.setAttribute('role', 'menu');
            menu.setAttribute('aria-label', 'Installed local models');
            menu.style.minWidth = bounds.width + 'px';
            menu.style.left = bounds.left + 'px';
            menu.style.top = (bounds.bottom + 6) + 'px';
            for (const name of names) {
                const option = document.createElement('button');
                option.type = 'button';
                option.className = 'naadan-model-option';
                option.setAttribute('role', 'menuitemradio');
                option.setAttribute('aria-checked', String(name === current.model));
                option.textContent = name;
                option.dataset.naadanAction = 'model';
                option.dataset.naadanValue = name;
                menu.appendChild(option);
            }
            document.body.appendChild(menu);
            (menu.querySelector('[aria-checked="true"]') || menu.firstElementChild)?.focus();
        }
        const cards = [...document.querySelectorAll('.center .card')];
        const titled = title => cards.find(card => card.querySelector('.ct')?.textContent.includes(title));
        const resume = titled('Resume last task');
        const system = titled('System');
        const models = titled('Models installed');

        function patchCards(state) {
            const data = state.system || {};
            if (system) {
                const lines = [...system.querySelectorAll('.row')];
                [data.ram, data.gpu].forEach((meter, index) => {
                    const row = lines[index];
                    const metric = row?.querySelector('.mono');
                    const bar = row?.nextElementSibling?.querySelector('b');
                    if (metric) metric.textContent = meter?.text || 'Unavailable';
                    if (bar) {
                        bar.style.width = Math.max(0, Math.min(100, meter?.percent || 0)) + '%';
                    }
                });
                const speed = lines[2]?.querySelector('.mono');
                if (speed) speed.textContent = data.speed || 'Not measured yet';
            }
            if (models) {
                const count = models.querySelector('.ct .mono');
                if (count) count.textContent = String((state.models || []).length);
                const list = models.querySelector('.ct + div');
                if (list) {
                    list.replaceChildren(...(state.models || []).slice(0, 4).map(name => {
                        const item = document.createElement('div');
                        item.textContent = name;
                        return item;
                    }));
                    if (!list.children.length) list.textContent = 'No local models reported.';
                }
                const add = [...models.children].find(node =>
                    node.dataset.naadanModelSettings !== undefined || node.textContent.trim() === 'Add model'
                );
                if (add && add.dataset.naadanModelSettings === undefined) {
                    add.replaceChildren('Model settings');
                    add.dataset.naadanModelSettings = '';
                    setup(add, 'settings');
                }
            }
            if (resume) {
                const title = resume.children[1]?.firstElementChild;
                const subtitle = title?.nextElementSibling;
                const age = resume.querySelector('.ct .mono');
                if (age) age.textContent = '';
                if (title) title.textContent = state.resume?.title || 'No saved work to resume yet.';
                if (subtitle) subtitle.textContent = state.resume ? 'Saved local work' : '';
                if (resume.children[2]) resume.children[2].hidden = true;
                if (state.resume?.id && title) {
                    setup(title, 'history');
                    title.dataset.naadanValue = state.resume.id;
                }
            }
        }
        function filterHistory() {
            const node = historyRoot;
            if (!node) return;
            const search = searchBox;
            const match = textOf(search).trim().toLowerCase();
            const rows = (current.history || []).filter(row => row.title.toLowerCase().includes(match));
            const ids = JSON.stringify(rows);
            if (node.__naadanRows === ids) return;
            const top = node.scrollTop;
            node.__naadanRows = ids;
            node.replaceChildren(...rows.map(historyNode));
            node.scrollTop = top;
            if (!rows.length) {
                node.textContent = match ? 'No matching conversations.' : 'No conversations yet.';
            }
        }
        function paint(raw) {
            let state;
            try { state = JSON.parse(raw); } catch { return; }
            if (!state || typeof state !== 'object') return;
            current = state;
            setSidebar(!state.sidebarCollapsed);
            if (assistantLabel) {
                assistantLabel.textContent = state.assistantName || 'Dot';
                assistantLabel.title = assistantLabel.textContent;
            }
            if (status && statusText) {
                statusText.textContent = state.modelStatus || 'Checking local AI';
                status.toggleAttribute('data-unavailable', !state.modelReady);
            }
            const editor = prompt();
            const [submittedText, revision] = state.submittedPrompt || [];
            if (revision && revision !== acknowledgedSend) {
                acknowledgedSend = revision;
                if (editor && textOf(editor) === submittedText) {
                    if (typeof editor.value === 'string') editor.value = '';
                    else editor.textContent = '';
                }
            }
            if (state.chat) globalThis.naadanPaintChat?.(state.chat);
            fill(editor, state.draft || '');
            filterHistory();
            patchCards(state);
            if (modelButton) {
                const text = modelButton.querySelector('.mono');
                if (text) text.textContent = (state.models || []).includes(state.model)
                    ? state.model : 'Choose a local model';
                modelButton.disabled = !(state.models || []).length;
            }
            const select = document.querySelector('select[data-naadan-model],select.sel');
            if (select) {
                const names = state.models || [];
                const selected = names.includes(state.model) ? state.model : '';
                const children = names.map(name => new Option(name, name));
                if (!selected) {
                    const empty = names.length ? 'Choose a local model' : 'No local models';
                    children.unshift(new Option(empty, ''));
                }
                select.replaceChildren(...children);
                select.value = selected;
                select.disabled = children.length === 1 && !selected;
            }
            for (const node of document.querySelectorAll('[data-naadan-current-model]')) {
               node.textContent = (state.models || []).includes(state.model) ? state.model : '';
            }
            for (const node of document.querySelectorAll('main button[data-naadan-action^="mode-"]')) {
                const selected = node.dataset.naadanAction === 'mode-' + state.mode;
                node.disabled = !!state.busy;
                node.title = state.busy ? 'Wait for the current reply to finish.' : '';
                node.setAttribute('aria-pressed', String(selected));
                node.style.background = selected ? 'var(--card)' : 'transparent';
                node.style.color = selected ? 'var(--tx)' : 'var(--mu)';
            }
        }

        function dispatch(event, action, value) {
            if (!event.isTrusted || !action) return;
            if (workTimer) {
                clearTimeout(workTimer);
                workTimer = null;
                const form = workForm();
                if (form && action !== 'workspace-work-submit') bridge.action('workspace-work-draft', form);
            }
            if (action === 'workspace-work-submit') value = workForm();
            if (siteTimer) {
                clearTimeout(siteTimer);
                siteTimer = null;
                const form = siteForm();
                if (form && action !== 'workspace-sites-submit') bridge.action('workspace-sites-draft', form);
            }
            if (action === 'workspace-sites-submit') value = siteForm();
            if (action === 'collapse') {
                const wasCollapsed = side?.hasAttribute('data-naadan-collapsed');
                setSidebar(wasCollapsed, true);
                bridge.action('sidebar', wasCollapsed ? 'open' : 'closed');
                if (wasCollapsed) side?.querySelector('[aria-label="Collapse sidebar"]')?.focus();
            } else if (action === 'model-menu') {
                openModelMenu();
            } else if (action === 'suggestion') {
                const editor = prompt();
                if (editor && !textOf(editor).trim()) {
                    fill(editor, value);
                    bridge.action('draft', value);
                }
                editor?.focus();
            } else {
                if (action === 'model') closeModelMenu();
                if (action === 'send') clearTimeout(saveTimer);
                const draftActions = [
                    'mode-chat','mode-code','work','sites','dot','new-chat','history','theme','settings'
                ];
                if (draftActions.includes(action) && prompt()) {
                    clearTimeout(saveTimer);
                    bridge.action('draft', textOf(prompt()));
                }
                bridge.action(action, value || '');
            }
            event.preventDefault();
            event.stopImmediatePropagation();
        }
        document.addEventListener('click', event => {
            const node = event.target.closest('button,[role="button"],[data-naadan-action]');
            if (!node || node.matches('select,input,textarea')) return;
            const action = actionFor(node);
            const theme = (node.getAttribute('aria-label') || '').toLowerCase();
            let value = action === 'send' ? textOf(prompt()) : node.dataset.naadanValue || '';
            if (action === 'theme') {
                value = theme.includes('dark') ? 'dark' : theme.includes('light') ? 'light' : '';
            } else if (action === 'workspace-dot-send') {
                value = textOf(document.querySelector('input[aria-label="Command"]'));
            }
            dispatch(event, action, value);
        }, true);
        document.addEventListener('keydown', event => {
            if (!event.isTrusted || event.isComposing) return;
            if (event.key === 'Escape') {
                const hadModelMenu = Boolean(menu);
                closeModelMenu();
                if (!hadModelMenu && searchToggle && !searchPanel.hidden &&
                    (searchPanel.contains(event.target) || event.target === searchToggle)) {
                    event.preventDefault();
                    setSearchOpen(false, true);
                }
            } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
                const search = searchBox;
                if (search) { event.preventDefault(); focusHistorySearch(); }
            } else if (event.target === prompt() && event.key === 'Enter' && !event.shiftKey) {
                dispatch(event, 'send', textOf(prompt()));
            } else if (event.target.matches('input[aria-label="Command"]') && event.key === 'Enter') {
                dispatch(event, 'workspace-dot-send', textOf(event.target));
            } else if (
                event.target.matches('[role="button"]:not(button)') && ['Enter', ' '].includes(event.key)
            ) {
                dispatch(event, actionFor(event.target), event.target.dataset.naadanValue || '');
            }
        }, true);
        document.addEventListener('change', event => {
            if (event.target.matches('[data-naadan-work-task]')) {
                dispatch(event, 'workspace-work-select', event.target.value);
            } else if (event.target.matches('[data-naadan-site-version]')) {
                dispatch(event, 'workspace-sites-version', event.target.value);
            } else if (event.target.matches('select[data-naadan-model],select.sel')) {
                dispatch(event, 'model', event.target.value);
            }
        }, true);
        document.addEventListener('input', event => {
            if (!event.isTrusted) return;
            if (event.target.matches('[data-naadan-work-prompt]')) {
                clearTimeout(workTimer);
                const value = workForm();
                if (value) workTimer = setTimeout(() => {
                    workTimer = null;
                    bridge.action('workspace-work-draft', value);
                }, 150);
            } else if (event.target.matches('[data-naadan-site-name],[data-naadan-site-prompt]')) {
                clearTimeout(siteTimer);
                const value = siteForm();
                if (value) siteTimer = setTimeout(() => {
                    siteTimer = null;
                    bridge.action('workspace-sites-draft', value);
                }, 150);
            } else if (event.target === prompt()) {
                clearTimeout(saveTimer);
                const draft = textOf(event.target);
                saveTimer = setTimeout(() => bridge.action('draft', draft), 120);
            } else if (event.target === searchBox) {
                refreshSearchLabel();
                filterHistory();
            }
        }, true);
        bridge.changed.connect(paint);
        bridge.state(raw => {
            paint(raw);
            bridge.shown();
        });
    });
})();
"""


class ExactHomeBridge(QObject):
    changed = Signal(str)
    ready = Signal()
    painted = Signal()

    def __init__(
        self, parent, window, active: Callable[[], bool], on_theme=None, on_action=None, extra_state=None
    ):
        super().__init__(parent)
        self.window = window
        self._active = active
        self._on_theme = on_theme
        self._on_action = on_action
        self._extra_state = extra_state
        self._history: dict[str, str] = {}
        self._last_state: dict | None = None
        self._sidebar_collapsed = False
        self._submitted_prompt = ("", 0)

    @Slot(result=str)
    def state(self) -> str:
        return json.dumps(self._snapshot())

    def _snapshot(self) -> dict:
        if not self._active():
            return {}
        window = self.window
        try:
            rows = window.conversations.history("")
        except (OSError, sqlite3.Error):
            rows = []
        self._history = {str(row["id"]): str(row["title"])[:160] for row in rows}
        names = [
            name for name in window._model_names[:50]
            if isinstance(name, str) and len(name) < _MAX_MODEL_NAME
        ]
        cards = getattr(window, "home_cards", None)
        resume = cards.current_chat if cards else None
        if resume:
            self._history[str(resume["id"])] = str(resume["title"])[:160]
        readings = {
            key: {"text": meter.amount.text(), "percent": max(0, meter.fill.value())}
            for key in ("ram", "gpu")
            if cards and (meter := getattr(cards, key, None))
        }
        if cards and hasattr(cards, "speed"):
            readings["speed"] = cards.speed.text()
        result = {
            "system": readings,
            "resume": {"id": str(resume["id"]), "title": str(resume["title"])[:160]} if resume else None,
            "theme": "dark" if window.property("themeMode") == "dark" else "light",
            "draft": window.composer.toPlainText()[:_MAX_PROMPT],
            "mode": "code" if window.mode.currentText() == "Code" else "chat",
            "assistantName": window.assistants.page.transcript.assistant_name,
            "sidebarCollapsed": self._sidebar_collapsed,
            "submittedPrompt": self._submitted_prompt,
            "busy": quiet_busy(window),
            "model": window.config.model,
            "models": names,
            "modelReady": window.config.model in names and getattr(window, "_health_ready", False),
            "modelStatus": (
                "Offline · Running locally"
                if window.config.model in names and getattr(window, "_health_ready", False)
                else "Choose a local model" if names else "Local AI not ready"
            ),
            "history": [{"id": key, "title": title} for key, title in self._history.items()],
        }
        if self._extra_state is not None:
            chat = self._extra_state(window)
            if isinstance(chat, dict):
                result["chat"] = chat
        return result

    @Slot()
    def shown(self) -> None:
        if self._active():
            self.ready.emit()
            self.painted.emit()

    def sync(self) -> None:
        if self._active():
            state = self._snapshot()
            if state != self._last_state:
                self._last_state = state
                self.changed.emit(json.dumps(state))

    @Slot(str, str)
    def action(self, name: str, value: str) -> None:
        """Allowlisted native actions; the isolated authored event layer vets user gestures."""
        limit = MAX_EDITOR_EVENT if name in {
            "workspace-sites-draft", "workspace-sites-submit", "workspace-work-draft", "workspace-work-submit"
        } else _MAX_PROMPT
        if not self._active() or len(value) > limit:
            return
        if name == "history" and (value not in self._history or not _HISTORY_IDS.fullmatch(value)):
            return
        scoped = name in _NATIVE_NAV or name in CHAT_ACTIONS or _WORKSPACE_ACTION.fullmatch(name)
        if self._on_action and scoped and self._on_action(name, value):
            return
        window = self.window
        if name == "draft":
            self._draft(value)
        elif name == "send":
            if value.strip() and not window.is_busy():
                self._draft(value)
                if window.mode.currentIndex() == 1:
                    window.mode.setCurrentText("Chat")  # A saved legacy Work draft isn't Code.
                window.send_desktop()
                if not window.composer.toPlainText():
                    _, revision = self._submitted_prompt
                    self._submitted_prompt = (value, revision + 1)
                self.sync()
        elif name == "new-chat":
            window.new_chat()
            self.sync()
        elif name == "history":
            self._open_history(value)
        elif name in ("mode-chat", "mode-code"):
            if not quiet_busy(window):
                window.mode.setCurrentText("Chat" if name == "mode-chat" else "Code")
                self.sync()
        elif name == "sidebar" and value in ("open", "closed"):
            self._sidebar_collapsed = value == "closed"
            self.sync()
        elif name in ("work", "sites", "dot") and not window.is_busy():
            window.nav.setCurrentRow({"work": 1, "sites": 7, "dot": 8}[name])
        elif name == "call":
            window.voice_call.open()
        elif name == "settings":
            window.toggle_settings()
        elif name == "theme":
            mode = value if value in ("light", "dark") else (
                "light" if window.property("themeMode") == "dark" else "dark"
            )
            window.change_theme(mode)
            if self._on_theme:
                self._on_theme(mode)
        elif name == "model" and value in window._model_names and not window.is_busy():
            window.model.setCurrentText(value)
            self.sync()

    def _draft(self, value: str) -> None:
        if self.window.composer.toPlainText() != value:
            self.window.composer.setPlainText(value)

    def _open_history(self, value: str) -> None:
        if value in self._history and _HISTORY_IDS.fullmatch(value):
            item = QListWidgetItem(self._history[value])
            item.setData(Qt.ItemDataRole.UserRole, int(value))
            shell = getattr(self.window, "exact_shell", None)
            if shell is None:
                self.window.open_conversation(item)
            else:
                with shell.hold_route():
                    self.window.open_conversation(item, lazy_native=True)
            self.sync()


def install_home_bridge(
    view, window, *, active: Callable[[], bool], on_theme=None, on_action=None,
    extra_state=None, extra_script: str = ""
) -> ExactHomeBridge:
    """Install on a sealed, audited page before loading its document."""
    page = view.page()
    source = QFile(":/qtwebchannel/qwebchannel.js")
    if not source.open(QIODevice.OpenModeFlag.ReadOnly):
        raise RuntimeError("The bundled desktop interaction bridge is unavailable.")
    try:
        library = bytes(source.readAll()).decode("utf-8")
    finally:
        source.close()

    channel = QWebChannel(page)
    bridge = ExactHomeBridge(
        channel, window, active, on_theme=on_theme, on_action=on_action, extra_state=extra_state
    )
    channel.registerObject("naadanHome", bridge)
    page.setWebChannel(channel, _WORLD)

    script = QWebEngineScript()
    script.setName("Naadan authored Home interactions")
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(_WORLD)
    script.setRunsOnSubFrames(False)
    script.setSourceCode("\n".join((library, extra_script, _SCRIPT)))
    page.scripts().insert(script)
    return bridge
