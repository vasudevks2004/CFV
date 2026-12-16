"""Trusted rendering for the exact Work boards, using only scoped app-owned state."""

WORK_SCRIPT = r"""(state) => {
 const grid = document.querySelector('main.main > .pg');
 const panels = grid?.querySelectorAll(':scope > .pnl');
 if (!panels || panels.length !== 2) return;
 const [plan, draft] = panels;
 const head = grid.previousElementSibling?.querySelector('button.btn');
 if (head) {
   head.type = 'button';
   head.dataset.naadanAction = 'workspace-new-task';
   head.disabled = !!state.busy;
   if (!head.parentElement.querySelector('[data-naadan-action=workspace-back-to-chat]')) {
     const back = document.createElement('button');
     back.type = 'button';
     back.className = 'btn2';
     back.dataset.naadanAction = 'workspace-back-to-chat';
     back.textContent = 'Back to chat';
     back.style.marginInlineEnd = '8px';
     head.before(back);
   }
 }
 const stateKey = JSON.stringify(state);
 if (grid.dataset.liveWork === stateKey) return;
 grid.dataset.liveWork = stateKey;
 if (!document.getElementById('work-live-style')) {
   const style = document.createElement('style');
   style.id = 'work-live-style';
   style.textContent = 'main.main>.pg>.pnl{min-width:0;scrollbar-width:thin;' +
     'scrollbar-color:var(--mu) var(--card);overflow:auto;overflow-wrap:anywhere}' +
     'main.main>.pg>.pnl:first-child{width:min(440px,45%)!important}' +
     'main.main>.pg>.pnl button{color:var(--tx)}' +
     'main.main button:disabled{opacity:.6;cursor:not-allowed}' +
     '@media(max-width:800px){main.main>.pg{padding-inline:20px;gap:12px}' +
     'main.main>.pg>.pnl{padding:16px}}' +
     '@media(max-width:660px){main.main{overflow:auto}' +
     'main.main>.pg{display:block;flex:none}' +
     'main.main>.pg>.pnl:first-child{width:auto!important;margin-bottom:12px}}';
   document.head.append(style);
 }
 const el = (tag, text, cls='', css='') => {
   const node = document.createElement(tag);
   node.className = cls;
   if (css) node.style.cssText = css;
   if (text) node.textContent = text;
   return node;
 };
 const attr = '[data-naadan-work-identity]';
 let composer = grid.parentElement.querySelector(attr);
 if (!state.editor) composer?.remove();
 else {
   if (!composer) {
     composer = el('section', '', '', 'flex:none;margin:0 clamp(20px,3vw,40px) 20px;' +
       'background:var(--card);border:1px solid var(--bd);border-radius:16px;padding:12px;min-width:0;');
     composer.setAttribute('aria-label', 'Work composer');
     const textarea = el('textarea', '', '', 'box-sizing:border-box;width:100%;min-height:52px;' +
       'max-height:24vh;resize:vertical;border:1px solid var(--bd);background:var(--side);color:var(--tx);' +
       'border-radius:10px;padding:9px 11px;font:inherit');
     textarea.dataset.naadanWorkPrompt = '';
     textarea.maxLength = 8000;
     textarea.rows = 2;
     textarea.placeholder = 'Describe the task you want to run…';
     textarea.setAttribute('aria-label', 'Work task prompt');
     const controls = el('div', '', '', 'display:flex;align-items:center;gap:8px;flex-wrap:wrap;' +
       'margin-top:8px');
     const select = el('select', '', '', 'max-width:min(100%,280px);text-overflow:ellipsis;' +
       'padding:7px;border:1px solid var(--bd);border-radius:9px;background:var(--side);color:var(--tx)');
     select.dataset.naadanWorkTask = '';
     select.dataset.naadanAction = 'workspace-work-select';
     select.setAttribute('aria-label', 'Saved Work tasks');
     const status = el('span', '', '', 'margin-inline-end:auto;color:var(--mu);font-size:12px');
     status.dataset.workRunStatus = '';
     status.setAttribute('role', 'status');
     const submit = el('button', 'Run task', 'btn',
       'background:var(--ac);color:var(--acx);border-radius:9px;padding:8px 12px');
     submit.type = 'button'; submit.dataset.naadanAction = 'workspace-work-submit';
     const stop = el('button', 'Stop', 'btn2');
     stop.type = 'button'; stop.dataset.naadanAction = 'workspace-work-stop';
     controls.append(select, status, stop, submit);
     composer.append(textarea, controls);
     grid.after(composer);
   }
   const identity = String(state.identity ?? '');
   const prompt = composer.querySelector('[data-naadan-work-prompt]');
   const value = String(state.prompt ?? '');
   const clear = state.cleared_prompt;
   const valid = Array.isArray(clear) && clear.length === 2 && typeof clear[0] === 'string'
     && clear[1] != null;
   if (composer.dataset.naadanWorkIdentity !== identity) {
     composer.dataset.naadanWorkIdentity = identity;
     prompt.value = value;
     prompt.dataset.baseline = value;
     prompt.dataset.clearRevision = valid ? String(clear[1]) : '';
   } else {
     if (valid && prompt.dataset.clearRevision !== String(clear[1])) {
       prompt.dataset.clearRevision = String(clear[1]);
       if (prompt.value === clear[0]) {
         prompt.value = '';
         prompt.dataset.baseline = '';
       }
     }
     if (prompt.value === value) prompt.dataset.baseline = value;
     else if (document.activeElement !== prompt && prompt.value === prompt.dataset.baseline) {
       prompt.value = value;
       prompt.dataset.baseline = value;
     }
   }
   const select = composer.querySelector('[data-naadan-work-task]');
   const tasks = Array.isArray(state.tasks) ? state.tasks.slice(0,100) : [];
   const signature = JSON.stringify(tasks);
   if (select.dataset.signature !== signature) {
     select.dataset.signature = signature;
     const placeholder = el('option', 'Saved tasks…');
     placeholder.value = '';
     placeholder.disabled = true;
     const options = tasks.map(task => {
       const option = el('option', String(task.label || 'Untitled task'));
       option.value = String(task.id ?? '');
       return option;
     });
     select.replaceChildren(placeholder, ...options);
   }
   const selected = String(state.selected_task ?? '');
   select.value = tasks.some(t => String(t.id) === selected) ? selected : '';
   select.hidden = !tasks.length;
   select.disabled = false;
   const status = composer.querySelector('[data-work-run-status]');
   const message = state.busy ? 'Running task…' : '';
   if (status.textContent !== message) status.textContent = message;
   composer.querySelector('[data-naadan-action=workspace-work-submit]').disabled = !!state.busy;
   const stop = composer.querySelector('[data-naadan-action=workspace-work-stop]');
   stop.hidden = !state.can_stop;
   stop.disabled = !state.can_stop;
 }
 const prior = document.activeElement;
 const focused = grid.contains(prior) ? prior.dataset.naadanAction : '';
 const planScroll = plan.scrollTop, draftScroll = draft.scrollTop;
 const muted = 'color:var(--mu)';
 const body = 'margin:0 0 14px;font-size:15px;line-height:25px;white-space:pre-wrap';
 const action = (label, actionID) => {
   const b=el('button', label, 'btn2');
   b.type='button';
   b.dataset.naadanAction=actionID;
   b.disabled=!!state.busy;
   return b;
 };
 const labelStyle = 'font-size:11.5px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;' + muted;
 plan.setAttribute('aria-label', 'Work plan');
 plan.replaceChildren(el('div', 'Plan', 'ct', labelStyle));
 if (state.title) plan.append(el('div', state.title, '',
   'font-size:18px;font-weight:600;margin:8px 0 6px;line-height:26px'));
 const steps = Array.isArray(state.steps) ? state.steps.slice(0, 12) : [];
 const statusMap = new Map([
   ['finished',['done','Completed']], ['working',['now','Running']],
   ['queued',['todo','Queued']], ['stopped',['todo','Stopped']], ['failed',['todo','Failed']]
 ]);
 for (const step of steps) {
   if (!step.title) continue;
   const status = step.state || step.status;
   const [icon, label] = statusMap.get(status) || ['todo', ''];
   const row = el('div', '', 'st');
   const circle = el('span', '', 'ck ' + icon);
   circle.setAttribute('aria-hidden', 'true');
   if (icon === 'done') {
     const ns = 'http://www.w3.org/2000/svg';
     const svg = document.createElementNS(ns, 'svg');
     svg.setAttribute('class','ic');
     svg.setAttribute('viewBox','0 0 24 24');
     svg.setAttribute('style','width:13px;height:13px;stroke-width:3');
     const path = document.createElementNS(ns,'path');
     path.setAttribute('d','M5 12l4 4 10-10');
     svg.append(path);
     circle.append(svg);
   }
   const title = el('span', step.title, '', status === 'queued' ? muted :
     status === 'working' ? 'font-weight:500' : '');
   row.append(circle, title);
   if (['working','stopped','failed'].includes(status)) {
     row.append(el('span', label.toLowerCase(), 'tag', 'margin-left:auto'));
   } else if (label) {
     row.setAttribute('aria-label', label + ': ' + step.title);
   }
   plan.append(row);
 }
 const issue = state.unavailable ? 'Could not read local work data.' : '';
 if (!plan.querySelector('.st')) plan.append(el('p',
   issue || (state.busy ? 'Waiting for the plan.' : 'No saved plan yet.'), '', muted));
 if (state.model) plan.append(el('div','Model: ' + state.model,'mono',
   'margin-top:auto;padding-top:16px;font-size:12px;' + muted));

 draft.setAttribute('aria-label', 'Work draft');
 const bar = el('div', '', '',
   'display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:18px');
 bar.append(el('span', 'Draft', 'tag'));
 if (state.result) {
   const controls = el('div', '', '', 'display:flex;gap:8px;flex-wrap:wrap');
   controls.append(action('Open draft', 'workspace-result'));
   if (state.can_copy) controls.append(action('Copy', 'workspace-copy-result'));
   if (state.can_export) controls.append(action('Export PDF', 'workspace-export-result'));
   bar.append(controls);
 }
 draft.replaceChildren(bar);
 if (!state.result) {
   const status = state.state === 'failed' ? 'Work failed before saving a draft.' :
     state.state === 'stopped' ? 'Work stopped before saving a draft.' :
     state.busy ? 'The draft is not saved yet.' : 'No saved draft yet.';
   if (state.live_preview) draft.append(el('p', state.live_preview, '', body)); else draft.append(el('p', issue || status, '', body + ';' + muted));
 } else {
   const preview = typeof state.preview === 'string' ? state.preview.slice(0, 4800).trim() : '';
   const heading = preview.match(/^#\s+([^\r\n]+)(?:\r?\n|$)/);
   const title = heading?.[1].trim().slice(0, 160) || state.title || state.result;
   draft.append(el('h2', title, 'h2', 'font-size:30px;margin-bottom:10px'));
   const prose = heading ? preview.slice(heading[0].length).trim() : preview;
   for (const block of prose.split(/\r?\n\s*\r?\n/).filter(Boolean).slice(0,8)) {
     const subhead = block.match(/^#{1,6}\s+([^\r\n]+)(?:\r?\n|$)/);
     if (subhead) draft.append(el('h3', subhead[1], '', 'font-size:17px;margin:8px 0'));
     const content = subhead ? block.slice(subhead[0].length).trim() : block;
     if (content) draft.append(el('p', content, '', body));
   }
   if (!prose && !heading) draft.append(
     el('p','Open the saved draft to view its contents.','',body+';'+muted));
   if (state.preview_limited || state.preview?.length > 4800) draft.append(
     el('p','Preview only. Open the draft to read the full result.','', body+';'+muted));
 }
 plan.scrollTop = planScroll;
 draft.scrollTop = draftScroll;
 if (focused) {
   [...grid.querySelectorAll('button[data-naadan-action]')]
     .find(b => b.dataset.naadanAction === focused)?.focus({preventScroll:true});
 }
}"""
