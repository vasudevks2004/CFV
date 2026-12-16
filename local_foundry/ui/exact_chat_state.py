"""Local transcript state for the audited Chat design, with no browser I/O."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from local_foundry.ui.exact_markdown import MARKDOWN_CSS, MARKDOWN_RENDER_SCRIPT, markdown_blocks

_ROWS = 80
_PER_MESSAGE = 24_000
_TOTAL = 160_000
_TRUNCATED = "…"
_STATES = {"finished", "working", "failed", "stopped", "pending", "queued"}


def _bounded(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: max(0, limit - 1)] + _TRUNCATED


def chat_snapshot(window: Any) -> dict[str, Any]:
    """Read only user/assistant messages in the current native conversation."""
    current = window.conversation_id
    empty = {"conversation": None, "title": "", "messages": [], "older": False}
    if type(current) is not int or current < 1:
        window._exact_chat_markdown = None
        return empty
    title = window.conversation_title.toolTip() or window.conversation_title.text()
    try:
        rows = window.store.rows(
            "SELECT id,role,substr(content,1,?) AS content,status, "
            "EXISTS(SELECT 1 FROM settings WHERE key='code_result:' || messages.id) AS code_result "
            "FROM messages WHERE conversation_id=? AND role IN ('user','assistant') ORDER BY id DESC LIMIT ?",
            (_PER_MESSAGE + 1, current, _ROWS + 1),
        )
    except (sqlite3.Error, OSError):
        return {**empty, "conversation": str(current), "title": _bounded(title, 160), "unavailable": True}

    # Keep the current board's already parsed history across streaming polls.
    # The shared parser's small global LRU otherwise churns on long histories.
    prior = getattr(window, "_exact_chat_markdown", None)
    prior_rows = prior[1] if prior and prior[0] == current else {}
    markdown_rows = {}
    live_id = window.live_response_id
    unsaved = getattr(window, "_unsaved_response", None)
    has_older = len(rows) > _ROWS
    budget = _TOTAL
    messages = []
    for row in rows[:_ROWS]:
        role = row["role"]
        status = row["status"]
        text = row["content"]
        if role == "assistant":
            if unsaved and row["id"] == unsaved[0]:
                text = unsaved[1]
                status = unsaved[2] or "working"
            elif row["id"] == live_id:
                # Streaming checkpoints lag behind the visible native reply.
                # Do not mutate the native buffers or perform another checkpoint.
                partial = window.partial[: _PER_MESSAGE + 1] + window.pending_tokens[: _PER_MESSAGE + 1]
                text = partial or text
                status = "working"
        if not budget:
            has_older = True
            break
        text = _bounded(text, min(budget, _PER_MESSAGE))
        budget -= len(text)
        messages.append(
            {
                "id": str(row["id"]),
                "role": role,
                "content": text,
                "status": status if status in _STATES else "finished",
                "code_result": bool(row.get("code_result")) and role == "assistant" and status == "finished",
            }
        )
        if role == "assistant" and status in {"finished", "failed", "stopped"} and text:
            cached = prior_rows.get(row["id"])
            parsed = cached[1] if cached and cached[0] == text else markdown_blocks(text)
            markdown_rows[row["id"]] = (text, parsed)
            messages[-1]["markdown"] = parsed
    window._exact_chat_markdown = (current, markdown_rows)
    return {
        "conversation": str(current),
        "title": _bounded(title, 160),
        "messages": list(reversed(messages)),
        "older": has_older,
    }


CHAT_RENDER_SCRIPT = r"""(() => {
    'use strict';
    // This module is injected in ApplicationWorld into an audited app-owned
    // static board. No incoming text is ever interpreted as markup.
    let active = null;
    let previousConversation = null;
    let previousOrder = '';
    let pending = null;
    let frameScheduled = false;
    const nodes = new Map();
    const renderMarkdown = __MARKDOWN_RENDER__;
    const styling = document.createElement('style');
    styling.textContent = __MARKDOWN_CSS__;
    document.head.append(styling);
    const clickTarget = '[aria-label="Message"]';

    function init() {
        const composer = document.querySelector(clickTarget)?.parentElement;
        const body = composer?.previousElementSibling;
        const example = body?.querySelector(':scope > .msgu');
        const assistant = example?.nextElementSibling;
        const title = body?.firstElementChild;
        if (!body || !example || !assistant?.firstElementChild || !title) return null;
        const userTemplate = example.cloneNode(false);
        const assistantTemplate = assistant.cloneNode(false);
        const iconTemplate = assistant.firstElementChild.cloneNode(true);
        const textTemplate = assistant.lastElementChild.cloneNode(false);
        const keepTitle = title.firstElementChild;
        title.replaceChildren(keepTitle);
        keepTitle.textContent = '';
        body.replaceChildren(title);
        body.style.overflowY = 'auto';
        body.style.overflowX = 'hidden';
        // Keep the reference's outer column, but leave room for the scroll
        // track and a gap so neither bubbles nor reply text touch the edge.
        body.style.boxSizing = 'border-box';
        body.style.maxWidth = '100%';
        body.style.minWidth = '0';
        body.style.paddingInlineEnd = '12px';
        body.style.scrollbarGutter = 'stable';
        body.style.scrollbarWidth = 'thin';
        body.style.scrollbarColor = 'var(--mu) var(--bg)';
        body.style.colorScheme = body.closest('.lm.dark') ? 'dark' : 'light';
        body.style.overscrollBehavior = 'contain';
        body.style.overflowAnchor = 'none';
        body.setAttribute('aria-label', 'Chat transcript');
        body.setAttribute('role', 'log');
        body.setAttribute('tabindex', '0');
        body.dataset.naadanTranscript = 'true';
        const notice = document.createElement('p');
        notice.style.margin = '0';
        notice.style.color = 'var(--mu)';
        notice.hidden = true;
        body.append(notice);
        const latest = document.createElement('button');
        latest.type = 'button';
        latest.className = 'btn2';
        latest.textContent = '↓ Latest';
        latest.setAttribute('aria-label', 'Jump to latest message');
        const stillAboveEnd = () => body.scrollHeight - body.clientHeight - body.scrollTop > 36;
        const updateLatest = () => { latest.style.display = stillAboveEnd() ? 'inline-flex' : 'none'; };
        updateLatest();
        body.addEventListener('scroll', updateLatest, {passive: true});
        latest.addEventListener('click', event => {
            if (event.isTrusted) body.scrollTop = body.scrollHeight;
        });
        composer.before(latest);
        const input = composer.querySelector(clickTarget);
        const send = composer.querySelector('button[aria-label="Send"]');
        const style = composer.querySelector('.btn2');
        if (style) style.dataset.naadanAction = 'chat-answer-style';
        const stop = control('chat-stop', 'Stop generating');
        const retry = control('chat-retry', 'Retry reply');
        for (const button of [stop, retry]) button.style.display = 'none';
        if (send) {
            const actions = document.createElement('div');
            actions.style.cssText = 'display:flex;gap:8px;align-items:center;flex-wrap:wrap;';
            send.before(actions);
            actions.append(stop, retry, send);
        }
        // A retry uses the native draft guard. Also disable it immediately in the
        // WebView while a just-typed draft is awaiting its native save callback.
        input?.addEventListener('input', () => { retry.disabled = Boolean(input.value.trim()); });
        return {body, title: keepTitle, userTemplate, assistantTemplate, iconTemplate, textTemplate, notice,
                updateLatest, stillAboveEnd, style, stop, retry, send, input};
    }

    const display = (element, value) => {
        if (element.style.display !== value) element.style.display = value;
    };

    function control(action, label, key) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn2';
        button.dataset.naadanAction = action;
        if (key) button.dataset.naadanValue = key;
        button.textContent = label;
        return button;
    }

    function makeEntry(ctx, message) {
        let outer;
        let inner;
        if (message.role === 'user') {
            outer = ctx.userTemplate.cloneNode(false);
            inner = outer;
            inner.style.whiteSpace = 'pre-wrap';
            inner.style.overflowWrap = 'anywhere';
        } else {
            outer = ctx.assistantTemplate.cloneNode(false);
            inner = ctx.textTemplate.cloneNode(false);
            inner.style.minWidth = '0';
            outer.append(ctx.iconTemplate.cloneNode(true), inner);
        }
        outer.dataset.naadanMessageId = message.id;
        outer.setAttribute('aria-label', message.role === 'user' ? 'You' : 'naadan.ai');
        if (message.role === 'user') return {outer, inner, text: null, status: null};
        const content = document.createElement('div');
        const controls = document.createElement('div');
        controls.style.cssText = 'display:none;align-items:center;gap:8px;margin-top:12px;flex-wrap:wrap';
        const copy = control('chat-copy', 'Copy', message.id);
        const read = control('chat-read', 'Read aloud', message.id);
        const project = control('chat-open-code', 'Open source folder', message.id);
        project.style.display = 'none';
        controls.append(copy, read, project);
        inner.append(content, controls);
        return {outer, inner: content, controls, read, project, text: null, status: null};
    }

    function patchEntry(entry, message, speaking, actionsEnabled) {
        if (entry.controls) {
            const finished = Boolean(actionsEnabled && message.content &&
                ['finished', 'failed', 'stopped'].includes(message.status));
            display(entry.controls, finished ? 'flex' : 'none');
            display(entry.project, finished && message.code_result ? 'inline-flex' : 'none');
            const playing = speaking === message.id;
            const label = playing ? 'Stop reading' : 'Read aloud';
            if (entry.read.textContent !== label) entry.read.textContent = label;
            if (entry.read.getAttribute('aria-pressed') !== String(playing))
                entry.read.setAttribute('aria-pressed', String(playing));
        }
        if (entry.text === message.content && entry.status === message.status) return;
        const previousText = entry.text;
        entry.text = message.content;
        entry.status = message.status;
        if (message.role === 'user') {
            entry.inner.textContent = message.content;
            return;
        }
        const statusLabel = {
            working: 'Generating…', failed: 'Could not finish this reply.',
            pending: 'Waiting…', queued: 'Waiting…', stopped: 'Stopped'
        }[message.status];
        const placeholder = statusLabel && !message.content ? statusLabel : '';
        if (message.markdown?.length) {
            entry.liveNode = null;
            renderMarkdown(entry.inner, message.markdown);
        } else {
            entry.inner.classList.remove('naadan-markdown');
            const value = placeholder || message.content;
            if (message.status === 'working') {
                // Keep one stable text node while streaming; parsing incomplete
                // fences shrinks/rebuilds the transcript and causes scroll jumps.
                if (!entry.liveNode) {
                    const line = document.createElement('div');
                    line.style.cssText = 'white-space:pre-wrap;overflow-wrap:anywhere';
                    entry.liveNode = document.createTextNode(value);
                    line.append(entry.liveNode);
                    entry.inner.replaceChildren(line);
                } else if (previousText && message.content.startsWith(previousText)) {
                    entry.liveNode.appendData(message.content.slice(previousText.length));
                } else {
                    entry.liveNode.data = value;
                }
            } else {
                entry.liveNode = null;
                const line = document.createElement('div');
                line.style.cssText = 'white-space:pre-wrap;overflow-wrap:anywhere';
                line.textContent = value;
                entry.inner.replaceChildren(line);
            }
        }
        if (statusLabel && message.content && message.status !== 'working') {
            const status = document.createElement('div');
            status.style.cssText = 'font-size:11.5px;margin-top:6px;color:var(--mu)';
            status.textContent = statusLabel;
            entry.inner.append(status);
        }
    }

    function paint(state) {
        if (!state || !Array.isArray(state.messages)) return;
        const ctx = active ?? (active = init());
        if (!ctx) return;
        const actionsEnabled = typeof state.answer_style === 'string';
        if (ctx.style && actionsEnabled) {
            if (ctx.style.textContent !== state.answer_style) ctx.style.textContent = state.answer_style;
            ctx.style.disabled = Boolean(state.busy);
        }
        if (ctx.send && actionsEnabled) ctx.send.disabled = Boolean(state.busy);
        display(ctx.stop, state.can_stop ? 'inline-flex' : 'none');
        display(ctx.retry, state.can_retry ? 'inline-flex' : 'none');
        ctx.retry.disabled = Boolean(ctx.input?.value.trim());
        const conversationChanged = previousConversation !== state.conversation;
        const order = state.messages.map(m => m.id).join(',');
        const reordered = conversationChanged || order !== previousOrder;
        const changed = reordered || state.messages.some(message => {
            const entry = nodes.get(message.id);
            return !entry || entry.status !== message.status || entry.text !== message.content;
        });
        const pin = changed && (conversationChanged || !ctx.stillAboveEnd());
        previousConversation = state.conversation;
        previousOrder = order;
        const title = state.title || 'Chat';
        if (ctx.title.textContent !== title) ctx.title.textContent = title;
        const notice = state.unavailable ? 'The local conversation could not be read.' :
            state.older ? 'Showing the latest messages from this conversation.' :
            !state.messages.length ? 'No messages in this conversation yet.' : '';
        ctx.notice.hidden = !notice;
        if (ctx.notice.textContent !== notice) ctx.notice.textContent = notice;
        if (reordered) {
            const incoming = new Set(state.messages.map(m => m.id));
            for (const [id, entry] of nodes) {
                if (!incoming.has(id) || conversationChanged) {
                    entry.outer.remove();
                    nodes.delete(id);
                }
            }
        }
        let next = ctx.notice.nextElementSibling;
        for (const message of state.messages) {
            let entry = nodes.get(message.id);
            if (!entry) {
                entry = makeEntry(ctx, message);
                nodes.set(message.id, entry);
            }
            if (reordered) {
                if (entry.outer !== next) ctx.body.insertBefore(entry.outer, next);
                next = entry.outer.nextElementSibling;
            }
            patchEntry(entry, message, state.speaking, actionsEnabled);
        }
        if (pin) ctx.body.scrollTop = ctx.body.scrollHeight;
        if (changed) ctx.updateLatest();
    }

    globalThis.naadanPaintChat = state => {
        if (!active || state?.conversation !== previousConversation) {
            pending = null;
            paint(state);
            return;
        }
        pending = state;
        if (frameScheduled) return;
        frameScheduled = true;
        requestAnimationFrame(() => {
            frameScheduled = false;
            if (!pending) return;
            const frame = pending;
            pending = null;
            paint(frame);
        });
    };
})();""".replace("__MARKDOWN_RENDER__", MARKDOWN_RENDER_SCRIPT).replace(
    "__MARKDOWN_CSS__", json.dumps(MARKDOWN_CSS)
)
