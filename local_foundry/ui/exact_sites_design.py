"""App-owned painter for the uploaded Sites board; data stays local."""

SITES_SCRIPT = r"""(state) => {
  const main = document.querySelector('main.main');
  const grid = main?.querySelector('.pg');
  if (!grid) return;
  grid.setAttribute('data-naadan-sites-grid','');
  if (!document.getElementById('sites-live-rows')) {
    const style = document.createElement('style');
    style.id = 'sites-live-rows';
    style.textContent = '@media(max-width:1100px){[data-naadan-sites-grid]{' +
      'grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:12px!important}}' +
      '@media(max-width:720px){[data-naadan-sites-grid]{grid-template-columns:minmax(0,1fr)!important}}' +
      '[data-naadan-sites-grid] .scard{min-width:0;align-items:stretch}';
    document.head.append(style);
  }
  const statusNames = {draft:'Draft', ready:'Ready', failed:'Needs attention',
                       building:'Building', stopped:'Stopped'};
  const cache = globalThis.__naadanSitesTemplates ||= new WeakMap();
  if (!cache.has(grid)) {
    const cards = [...grid.querySelectorAll(':scope > .scard')];
    const addTile = [...grid.children].find(node => !node.classList.contains('scard'));
    if (!cards.length || !addTile) return;
    // Keep the bundled skeletons and their styles, but discard sample records.
    const templates = cards.map(source => {
      const card = source.cloneNode(true);
      const detail = card.lastElementChild;
      const top = detail.firstElementChild;
      top.firstElementChild.textContent = '';
      const state = top.lastElementChild;
      [...state.childNodes].filter(n=>n.nodeType===3).forEach(node=>node.remove());
      detail.children[1].textContent = '';
      detail.children[2].textContent = '';
      return card;
    });
    cache.set(grid, {templates, addTile:addTile.cloneNode(true)});
  }
  const {templates, addTile} = cache.get(grid);
  const setup = (source, action, label, value='') => {
    const control = document.createElement('button');
    control.type = 'button';
    control.className=source.className;
    control.style.cssText=source.style.cssText;
    control.style.textAlign='left';
    control.style.color='inherit';
    control.style.cursor='pointer';
    control.style.padding='0';
    control.append(...source.childNodes);
    control.dataset.naadanAction=action;
    control.dataset.naadanValue=value;
    control.setAttribute('aria-label',label);
    control.disabled=!!state.busy;
    control.style.opacity=control.disabled?'0.65':'';
    return control;
  };
  const topButton=[...main.querySelectorAll('button')]
    .find(b=>b.textContent.trim().toLowerCase()==='new site' && !grid.contains(b));
  if(topButton){
    topButton.dataset.naadanAction='workspace-new-site';
    topButton.disabled=!!state.busy;
  }
  const oldAction = document.activeElement?.dataset.naadanAction;
  const oldValue = document.activeElement?.dataset.naadanValue;
  const currentScroll = grid.scrollTop;
  const cards=(state.items||[]).slice(0,36).map((row,index)=>{
    if(typeof row.id!=='string'||!row.id||typeof row.title!=='string') return null;
    const card=templates[index%templates.length].cloneNode(true);
    const detail=card.lastElementChild;
    const header=detail.firstElementChild;
    header.firstElementChild.textContent=row.title;
    header.firstElementChild.style.cssText += ';overflow:hidden;text-overflow:ellipsis;white-space:nowrap';
    const status=header.lastElementChild;
    status.style.whiteSpace='nowrap';
    status.firstElementChild.style.background=row.status==='ready'?'var(--pd)':'var(--mu)';
    status.append(document.createTextNode(statusNames[row.status]||'Saved locally'));
    detail.children[1].textContent='Local site';
    // Show actual local record metadata rather than fabricated ages or localhost ports.
    const date=typeof row.updated_at==='string'? new Date(row.updated_at):null;
    detail.children[2].textContent=date && Number.isFinite(date.getTime())
      ? 'Edited '+new Intl.DateTimeFormat(undefined,{dateStyle:'medium'}).format(date) : '';
    return setup(card,'workspace-site','Open '+row.title,row.id);
  }).filter(Boolean);
  const create=setup(addTile.cloneNode(true),'workspace-new-site','Describe a new site');
  create.style.background='transparent';
  create.style.color='var(--mu)';
  grid.style.overflow='auto';
  grid.style.gridTemplateRows='repeat(2,minmax(235px,1fr))';
  grid.style.gridAutoRows='minmax(235px,1fr)';
  grid.replaceChildren(...cards,create);
  grid.scrollTop=currentScroll;
  if(state.unavailable){
    const notice=document.createElement('p');
    notice.setAttribute('role','status');
    notice.textContent='Could not read local sites.';
    grid.append(notice);
  }
  if(oldAction && oldValue!==undefined){
    const match=[...grid.querySelectorAll('button')].find(b=>b.dataset.naadanAction===oldAction
       && b.dataset.naadanValue===oldValue);
    if(match&&!match.disabled)match.focus({preventScroll:true});
  }
}"""
