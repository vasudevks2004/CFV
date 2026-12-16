"""Sealed Sites editor presentation; native controllers own every operation."""

SITES_EDITOR_SCRIPT = r"""(state) => {
  const main = document.querySelector('main.main');
  if(!main)return;
  if(!state.editor){
    main.querySelector('[data-naadan-sites-editor]')?.remove();
    for(const child of main.querySelectorAll(':scope > [data-naadan-sites-hidden]')){
      const old=child.dataset.naadanSitesHidden;
      child.removeAttribute('data-naadan-sites-hidden'); child.hidden=false;
      child.style.display=old;
    }
    return;
  }
  const node = (tag,text='') => {
    const e=document.createElement(tag); e.textContent=text; return e;
  };
  const styles=(el,css)=>{el.style.cssText=css; return el;};
  const button=(text,action)=> {
    const b=node('button',text);
    b.type='button'; b.className='btn';
    b.dataset.naadanAction='workspace-sites-'+action;
    return styles(b,'border:1px solid var(--bd);background:var(--card);color:var(--tx);'
      +'border-radius:11px;padding:9px 12px;cursor:pointer;font-size:13px');
  };
  const nativeLabel=(text,input)=>{
    const label=styles(node('label',text),'display:grid;gap:6px;font-weight:600;font-size:13px');
    label.append(input); return label;
  };
  const panel=(title)=>{
    const p=styles(node('section'),'border:1px solid var(--bd);border-radius:20px;'
      +'background:var(--card);padding:20px;min-width:0;display:grid;gap:14px;align-content:start');
    p.append(styles(node('h2',title),'font-size:17px;margin:0')); return p;
  };
  let shell=main.querySelector('[data-naadan-sites-editor]');
  if(!shell){
    // Replace only the main area below the exact theme and runtime header.
    for(const child of [...main.children])if(!child.classList.contains('top')){
      child.dataset.naadanSitesHidden=child.style.getPropertyValue('display');
      child.hidden=true; child.style.setProperty('display','none','important');
    }
    shell=styles(node('div'),'padding:12px clamp(18px,3vw,40px) 28px;overflow:auto;'
      +'display:grid;align-content:start;gap:18px;min-height:0;flex:1');
    shell.dataset.naadanSitesEditor='';
    const header=styles(node('header'),'display:grid;gap:9px;justify-items:start');
    const back=button('← Back to sites','back');
    header.append(back,node('h1','Site builder'));
    header.lastElementChild.className='h2';
    header.lastElementChild.style.margin='0';
    const layout=styles(node('div'),'display:grid;grid-template-columns:'
      +'repeat(auto-fit,minmax(min(100%,340px),1fr));gap:16px;align-items:start');
    const brief=panel('Site brief');
    const fieldStyle='box-sizing:border-box;border:1px solid var(--bd);border-radius:12px;'
      +'background:var(--side);color:var(--tx);font:inherit;padding:11px;width:100%;';
    const name=styles(node('input'),fieldStyle);
    name.dataset.naadanSiteName=''; name.maxLength=80; name.placeholder='Give your site a name';
    const prompt=styles(node('textarea'),fieldStyle+'min-height:145px;resize:vertical;');
    prompt.dataset.naadanSitePrompt=''; prompt.maxLength=8000;
    prompt.placeholder='Describe what you want to build or change';
    const status=styles(node('p'),'color:var(--mu);font-size:13px;margin:0');
    status.dataset.siteStatus=''; status.setAttribute('role','status');
    const readiness=styles(node('p'),'color:var(--mu);font-size:12px;margin:0');
    readiness.dataset.siteReadiness='';
    const notice=styles(node('p'),'color:var(--tx);font-size:13px;margin:0;white-space:pre-wrap');
    notice.dataset.siteNotice=''; notice.setAttribute('role','status');
    const submit=button('Create site','submit');
    submit.style.background='var(--ac)'; submit.style.color='var(--acx)';
    const actions=styles(node('div'),'display:flex;gap:8px;flex-wrap:wrap');
    actions.append(submit,button('Stop','stop'),button('Retry','retry'),button('Set up local tools','setup'));
    brief.append(nativeLabel('Site name',name),nativeLabel('What should the site do?',prompt),
      status,readiness,notice,actions);
    const preview=panel('Preview');
    const bar=styles(node('div'),'display:flex;gap:8px;flex-wrap:wrap');
    bar.append(button('Desktop','desktop'),button('Phone','phone'),button('Open preview','preview'));
    const stage=styles(node('div'),'border:1px solid var(--bd);background:var(--side);'
      +'border-radius:16px;min-height:168px;display:grid;place-items:center;overflow:hidden;padding:12px;');
    const pic=node('canvas');
    pic.setAttribute('role','img'); pic.setAttribute('aria-label','Saved screenshot');
    pic.style.cssText='display:block;object-fit:contain;max-width:100%;max-height:300px;border-radius:9px';
    pic.hidden=true;
    const blank=styles(node('span','No saved screenshot for this view.'),'font-size:13px;color:var(--mu)');
    blank.dataset.sitePreviewEmpty='';
    stage.append(pic,blank);
    const versions=styles(node('select'),fieldStyle);
    versions.dataset.naadanSiteVersion=''; versions.dataset.naadanAction='workspace-sites-version';
    const extra=styles(node('div'),'display:flex;gap:8px;flex-wrap:wrap');
    extra.append(button('History & details','details'),button('Expand screenshot','expand'),
      button('Checks','checks'),button('Recover draft','recover'));
    for(const key of ['description','activity','screenshot_caption']){
      const line=styles(node('p'),'font-size:13px;color:var(--mu);margin:0;white-space:pre-wrap');
      line.dataset.siteInfo=key; preview.append(line);
    }
    preview.append(bar,stage,nativeLabel('Version',versions),extra);
    layout.append(brief,preview);
    shell.append(header,layout); main.append(shell);
  }

  const name=shell.querySelector('[data-naadan-site-name]');
  const prompt=shell.querySelector('[data-naadan-site-prompt]');
  const identity=String(state.identity??state.site_id??'');
  shell.dataset.naadanSitesIdentity=identity;
  name.closest('label').style.display=state.existing?'none':'grid';
  const clear=state.cleared_prompt;
  if(prompt.dataset.identity===identity && Array.isArray(clear) && clear.length===2
      && typeof clear[0]==='string' && clear[1]!=null){
    const revision=String(clear[1]);
    if(prompt.dataset.clearRevision!==revision){
      prompt.dataset.clearRevision=revision;
      if(prompt.value===clear[0]){
        prompt.value='';
        prompt.dataset.baseline='';
      }
    }
  }
  for(const [input,key] of [[name,'name'],[prompt,'prompt']]){
    const value=String(state[key]??(key==='name'?state.title:'')??'');
    if(input.dataset.identity!==identity){
      delete input.dataset.clearRevision;
      if(input===prompt && Array.isArray(clear) && clear.length===2 && clear[1]!=null)
        input.dataset.clearRevision=String(clear[1]);
      input.dataset.identity=identity; input.value=value; input.dataset.baseline=value;
    } else if(input.value===value){
      input.dataset.baseline=value;
    } else if(document.activeElement!==input && input.value===input.dataset.baseline){
      input.value=value; input.dataset.baseline=value;
    }
  }
  const action=(id)=>shell.querySelector('[data-naadan-action=workspace-sites-'+id+']');
  const display=(el,on)=>{el.style.display=on?'':'none';};
  const savedName=String(state.title||'').trim();
  const heading=shell.querySelector('h1');
  heading.textContent=savedName||'Site builder';
  const status=shell.querySelector('[data-site-status]');
  status.textContent=state.status||(state.busy?'Working on your site.':'Ready when you are.');
  const ready=shell.querySelector('[data-site-readiness]');
  ready.textContent=typeof state.readiness==='string'?state.readiness:'';
  display(ready,!!ready.textContent);
  const notice=shell.querySelector('[data-site-notice]');
  notice.textContent=state.notice||''; display(notice,!!notice.textContent);
  const submit=action('submit');
  submit.textContent=state.submit_label||'Create site';
  submit.disabled=!!state.busy||state.can_submit===false;
  for (const [hint,key] of [['stop','can_stop'],['retry','can_retry'],['setup','can_setup']]){
    const b=action(hint); display(b,!!state[key]); b.disabled=!state[key];
  }
  action('preview').disabled=!state.can_preview;
  action('details').disabled=state.can_details===false;
  for(const [id,key] of [['expand','can_expand'],['checks','can_checks'],['recover','can_recover']]){
    const b=action(id); display(b,!!state[key]); b.disabled=!state[key];
  }
  for(const el of shell.querySelectorAll('[data-site-info]')){
    const value=state[el.dataset.siteInfo];
    el.textContent=typeof value==='string'?value:''; display(el,!!el.textContent);
  }
  for(const hint of ['desktop','phone']){
    const current=(state.viewport==='phone'?'phone':'desktop')===hint;
    action(hint).disabled=!state.can_preview;
    action(hint).setAttribute('aria-pressed',String(current));
    action(hint).style.background=current?'var(--acb)':'var(--card)';
  }
  const select=shell.querySelector('[data-naadan-site-version]');
  const versions=Array.isArray(state.versions)?state.versions:[];
  const signature=JSON.stringify(versions);
  if (select.dataset.signature!==signature) {
    select.dataset.signature=signature;
    const options=versions.map(v=>{
      const opt=node('option',v.label||'Saved version'); opt.value=v.id||''; return opt;
    });
    select.replaceChildren(...(options.length?options:[node('option','No saved versions')]));
  }
  if(versions.length && state.version)select.value=state.version;
  select.disabled=!versions.length||!!state.busy;
  const pic=shell.querySelector('canvas');
  const blank=shell.querySelector('[data-site-preview-empty]');
  const cache=globalThis.__naadanEditorDisplay ||= new WeakMap();
  const prefix='data:image/png;base64,';
  const data=typeof state.screenshot==='string' && state.screenshot.length<=8_000_000
    && state.screenshot.startsWith(prefix)
    && /^[A-Za-z0-9+/]+={0,2}$/.test(state.screenshot.slice(prefix.length))
    ? state.screenshot : '';
  const old=cache.get(pic);
  if(old?.data!==data || old?.identity!==identity) {
    const paint={data,identity};
    cache.set(pic,paint);
    pic.hidden=true; display(pic,false);
    blank.textContent=data?'Loading saved screenshot…':'No saved screenshot for this view.';
    display(blank,true);
    if(data){
      (async()=>{
        let bitmap;
        try {
          const raw=atob(data.slice(prefix.length));
          const bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));
          bitmap=await createImageBitmap(new Blob([bytes],{type:'image/png'}));
          if(cache.get(pic)!==paint || !pic.isConnected || !bitmap.width || !bitmap.height
             || bitmap.width>1040 || bitmap.height>720)throw new Error('Invalid capture');
          pic.width=bitmap.width; pic.height=bitmap.height;
          pic.getContext('2d').drawImage(bitmap,0,0);
          pic.hidden=false; display(pic,true); display(blank,false);
        } catch {
          if(cache.get(pic)===paint)blank.textContent='Saved screenshot could not be shown.';
        } finally { bitmap?.close(); }
      })();
    }
  }
}"""
