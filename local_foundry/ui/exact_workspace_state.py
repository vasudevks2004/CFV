"""Live values and scoped native handoffs for the exact workspace boards."""

import json
import sqlite3

from local_foundry.security import PolicyError
from local_foundry.ui.exact_markdown import MARKDOWN_RENDER_SCRIPT, markdown_blocks
from local_foundry.ui.exact_sites_design import SITES_SCRIPT
from local_foundry.ui.exact_sites_editor_design import SITES_EDITOR_SCRIPT
from local_foundry.ui.exact_work_design import WORK_SCRIPT
from local_foundry.ui.exact_work_results import result_action, result_state
from local_foundry.ui.exact_work_board import quiet_busy

_BOARDS = {"work", "sites", "dot"}
_MAX_PROMPT = 16000


def _sites(window):
    return window.mobile.sites.library.list_sites()[:36]


def workspace_state(window, board):
    if board not in _BOARDS:
        return {}
    try:
        if board == "sites":
            return {
                "busy": quiet_busy(window),
                "items": [
                    {
                        "id": str(row.get("id", "")),
                        "title": str(row.get("title", "Untitled"))[:160],
                        "status": str(row.get("status", ""))[:32],
                        "updated_at": str(row.get("updated_at", ""))[:50],
                        "current_version_id": str(row.get("current_version_id") or "")[:128],
                    }
                    for row in _sites(window)
                    if row.get("id")
                ],
            }
        if board == "dot":
            dot = window.assistants
            messages = [
                {
                    "role": msg.role, "text": msg.text[:8000],
                    **({"markdown": markdown_blocks(msg.text[:8000])} if msg.role == "assistant" else {}),
                }
                for msg in dot.context.messages()[-30:]
                if msg.role in {"user", "assistant"}
            ]
            if dot.pending is not None or dot.partial is not None:
                messages.append(
                    {
                        "role": "assistant",
                        "text": (dot.pending if dot.pending is not None else dot.partial or "")[:8000],
                        "streaming": dot.pending is None,
                    }
                )
            return {
                "name": dot.page.transcript.assistant_name[:80],
                "busy": quiet_busy(window) or dot.partial is not None,
                "ready": dot.ready,
                "messages": messages,
                "notice": dot.page.notice.text()[:320],
                "submitted": getattr(window, "_exact_dot_consumed", ("", 0)),
                "items": [
                    {"title": entry.title[:160], "status": "Missed" if entry.missed else "Delivered"}
                    for entry in dot.inbox.history()[:12]
                ],
                "upcoming": [
                    {"title": row.schedule.title[:160]}
                    for row in dot.inbox.reminders()[:12]
                    if row.status == "active"
                ],
            }
        ident = window.conversation_id
        work = window.store.setting(f"work_steps:{ident}") if ident is not None else None
        data = work if isinstance(work, dict) else {}
        steps = data.get("steps")
        return {
            "busy": window.is_busy(),
            "title": window.conversation_title.text()[:160] if ident is not None else "",
            "steps": [
                {
                    "title": str(s.get("title", ""))[:160],
                    "state": str(s.get("state") or s.get("status") or "")[:30],
                }
                for s in steps[:12]
                if isinstance(s, dict)
            ]
            if isinstance(steps, list)
            else [],
            "state": str(data.get("state", ""))[:30],
            "model": str(getattr(getattr(window, "config", None), "model", ""))[:128],
            **result_state(window),
        }
    except (OSError, RuntimeError, ValueError, sqlite3.Error, PolicyError):
        return {"unavailable": True}


_DOT_SCRIPT = r"""(state) => {
 const renderMarkdown = __MARKDOWN_RENDER__;
 const main = document.querySelector('main.main');
 if (!main) return;
 const button = (label, action, value='') => {
   const b = document.createElement('button'); b.type='button'; b.className='btn2';
   b.textContent=label; b.dataset.naadanAction=action; b.dataset.naadanValue=value;
   return b;
 };
 const element = (tag, value, cls='') => {
   const n=document.createElement(tag); n.textContent=value; n.className=cls; return n;
 };
 const draw=(panel,title,rows,empty)=>{
   if(!panel) return;
   panel.replaceChildren(element('div',title,'ct'), ...rows);
   if(!rows.length) panel.append(element('p',empty));
 };
 const panels=[...main.querySelectorAll('.pnl')];
 const empty = state.unavailable ? 'Could not read local data.' : '';
   const name=state.name||'Dot';
   const greeting=main.querySelector('h1');
   if(greeting)greeting.textContent="Hi Vasudev, I'm "+name+".";
   const subtitle=main.querySelector('h1 + .sub');
   if(subtitle)subtitle.textContent='Your on-device assistant for chats and reminders.';
   draw(panels[0], 'Recent actions',
     (state.items||[]).map(s=>element('div',s.title+' · '+s.status,'log')),
     empty||'No reminder deliveries yet.');
   const cmd=main.querySelector('input[aria-label=Command]');
   if(cmd){
     cmd.placeholder='Ask '+name+'…';
     const b=cmd.parentElement.querySelector('button');
     if(b){
       b.dataset.naadanAction='workspace-dot-send';
       b.type='button';
       b.textContent='Send';
       b.setAttribute('aria-label','Send message');
       b.title=state.busy?'Wait for the current task to finish.':
         state.ready===false?'Assistant is loading.':'Send message';
       b.disabled=!!state.busy || state.ready===false;
       b.style.cssText='background:var(--ac);color:var(--acx);border:0;border-radius:999px;' +
         'padding:9px 15px;flex:none';
     }
     cmd.setAttribute('aria-busy',String(!!state.busy));
     const [sent,revision]=state.submitted||[];
     if(revision && String(revision)!==cmd.dataset.lastSent){
       cmd.dataset.lastSent=String(revision);
       if(cmd.value.trim()===sent)cmd.value='';
     }
     let transcript=main.querySelector('[data-dot-transcript]');
     if(!transcript){
       transcript=document.createElement('div');
       transcript.dataset.dotTranscript='1';
       transcript.setAttribute('role','log');
       transcript.setAttribute('aria-label','Assistant conversation');
       transcript.style.cssText='width:min(560px,100%);max-height:180px;overflow:auto;margin-top:16px';
       cmd.parentElement.after(transcript);
     }
     const nearEnd=transcript.scrollHeight-transcript.scrollTop-transcript.clientHeight<40;
     const rows=state.messages||[];
     let msgs=transcript.querySelector('[data-dot-messages]');
     if(!msgs){
       msgs=document.createElement('div');
       msgs.dataset.dotMessages='';
       transcript.append(msgs,document.createElement('div'));
     }
     const notes=msgs.nextElementSibling;
     rows.forEach((message,index)=>{
       let row=msgs.children[index];
       if(!row){
         row=element('div','','log');
         row.style.cssText='display:block;white-space:pre-wrap;overflow-wrap:anywhere;margin-bottom:8px';
         row.append(element('strong',''),document.createElement('div'));
         msgs.append(row);
       }
       const label=(message.role==='user'?'You':name)+': ';
       if(row.firstElementChild.textContent!==label)row.firstElementChild.textContent=label;
       const mode=message.markdown?.length?'markdown':message.streaming?'live':'plain';
       if(row.renderedText===message.text && row.renderedMode===mode)return;
       const content=row.lastElementChild;
       if(mode==='markdown'){
         content.style.cssText='font-family:Inter,system-ui,sans-serif;font-size:14px;line-height:1.55';
         renderMarkdown(content,message.markdown);
       }else{
         content.classList.remove('naadan-markdown');
         content.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere';
         if(mode==='live' && row.renderedMode==='live' && content.firstChild?.nodeType===Node.TEXT_NODE
               && message.text.startsWith(row.renderedText)){
           content.firstChild.appendData(message.text.slice(row.renderedText.length));
         }else content.textContent=message.text;
       }
       row.renderedText=message.text;
       row.renderedMode=mode;
     });
     while(msgs.childElementCount>rows.length)msgs.lastElementChild.remove();
     const waiting=state.busy && (!rows.length || !rows.at(-1)?.text) ? 'Waiting for the current task.' : '';
     const note=[state.notice,waiting,state.ready===false?'Assistant is loading.':''].filter(Boolean).join('\n');
     if(notes.textContent!==note)notes.textContent=note;
     if(state.busy)transcript.setAttribute('aria-busy','true');
     else transcript.removeAttribute('aria-busy');
     if(nearEnd)transcript.scrollTop=transcript.scrollHeight;
     transcript.hidden=!rows.length&&!note;
   }
   main.querySelectorAll('.sug').forEach(n=>n.remove());
   if(panels[0]){
     for(const row of state.upcoming||[])panels[0].append(element('div',row.title+' · Scheduled','log'));
     panels[0].append(button('Open '+name+' controls','workspace-native'));
   }

}""".replace("__MARKDOWN_RENDER__", MARKDOWN_RENDER_SCRIPT)


def workspace_paint_script(board, state):
    if board not in _BOARDS:
        raise ValueError("Unknown workspace board")
    if board == "sites":
        editor = f"({SITES_EDITOR_SCRIPT})({json.dumps(state)})"
        return editor if state.get("editor") else editor + f";({SITES_SCRIPT})({json.dumps(state)})"
    script = {"work": WORK_SCRIPT, "dot": _DOT_SCRIPT}[board]
    return f"({script})({json.dumps(state)})"


def workspace_intent(window, board, action, value, *, show_native):
    """Call only after validating a trusted gesture on the active board."""
    if board not in {"work", "dot"} or not isinstance(value, str) or len(value) > _MAX_PROMPT:
        return False
    if action == "workspace-native":
        show_native()
        return True
    if window.is_busy():
        return False
    if board == "work" and action == "workspace-new-task" and window.save_current_draft():
        window.new_chat()
        window.mode.setCurrentIndex(1)
        window.composer.setFocus()
        return True
    if board == "work" and not value and result_action(window, action):
        return True
    if board == "work" and action == "workspace-result" and window._work_result_path:
        window.open_work_result()
        return True
    if board == "dot" and action == "workspace-dot-send" and value.strip():
        dot = window.assistants
        if not dot.ready or dot.partial is not None:
            return False
        dot.page.composer.setPlainText(value)
        dot.submit_desktop()
        if not dot.page.composer.toPlainText():
            _, previous = getattr(window, "_exact_dot_consumed", ("", 0))
            window._exact_dot_consumed = (value.strip(), previous + 1)
        return True
    return False
