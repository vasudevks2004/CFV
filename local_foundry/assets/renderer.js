import mermaid from './vendor/mermaid/mermaid.esm.min.mjs';
mermaid.initialize({startOnLoad:false,securityLevel:'strict',theme:'neutral',suppressErrorRendering:true,maxEdges:200,maxTextSize:50000});
let chart;
function tone(key) {
  return getComputedStyle(document.documentElement).getPropertyValue('--' + key).trim();
}
function chartColors() {
  return [tone('accent_text'), '#6f9cca', '#d49746', '#ac73ad', '#3c988d'];
}
function styleChart(data) {
  const colors = chartColors();
  data.datasets.forEach((series, index) => {
    series.borderColor = series.backgroundColor = colors[index % colors.length];
  });
}
window.setFoundryPalette = palette => {
  for (const key of ['bg','text','muted','border','accent_soft','accent_text','accent_edge']) {
    if (/^#[0-9a-f]{6}$/i.test(palette[key])) {
      document.documentElement.style.setProperty('--' + key, palette[key]);
    }
  }
  Chart.defaults.color = tone('text');
  Chart.defaults.borderColor = tone('border');
  if (chart) {
    styleChart(chart.data);
    chart.update('none');
  }
};
window.setFoundryPalette({});
window.renderFoundry = async spec => {
  const drawing=document.getElementById('drawing');
  drawing.replaceChildren();
  document.getElementById('explanation').textContent=spec.explanation;
  try {
    if(chart){chart.destroy();chart=null;}
    if(spec.kind==='mermaid'){
      await mermaid.parse(spec.source);
      const result=await mermaid.render('foundryDiagram',spec.source);
      drawing.innerHTML=result.svg;
    } else if(spec.kind==='math') {
      katex.render(spec.source,drawing,{throwOnError:true,trust:false,strict:'error',displayMode:true,maxExpand:1000});
    } else if(spec.kind==='chart') {
      const data=JSON.parse(spec.source);
      const canvas=document.createElement('canvas');drawing.append(canvas);
      styleChart(data);
      chart=new Chart(canvas,{type:data.type,data:{labels:data.labels,datasets:data.datasets},options:{animation:false,responsive:true}});
    } else throw new Error('Unknown visualization kind');
    console.log('FOUNDRY_RENDER:'+JSON.stringify({ok:true}));
  } catch(error) {
    drawing.textContent=spec.source;
    console.log('FOUNDRY_RENDER:'+JSON.stringify({ok:false,error:String(error)}));
  }
};
