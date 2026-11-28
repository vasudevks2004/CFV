import mermaid from './vendor/mermaid/mermaid.esm.min.mjs';
mermaid.initialize({startOnLoad:false,securityLevel:'strict',theme:'neutral',suppressErrorRendering:true,maxEdges:200,maxTextSize:50000});
let chart;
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
      const colors=['#3d956b','#728ec2','#c99550','#ac73ad','#7c9e9a'];
      chart=new Chart(canvas,{type:data.type,data:{labels:data.labels,datasets:data.datasets.map((set,i)=>({...set,borderColor:colors[i],backgroundColor:colors[i]}))},options:{animation:false,responsive:true}});
    } else throw new Error('Unknown visualization kind');
    console.log('FOUNDRY_RENDER:'+JSON.stringify({ok:true}));
  } catch(error) {
    drawing.textContent=spec.source;
    console.log('FOUNDRY_RENDER:'+JSON.stringify({ok:false,error:String(error)}));
  }
};
