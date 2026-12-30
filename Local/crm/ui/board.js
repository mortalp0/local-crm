export default function({parentElement,data,setTriggerValue}) {
 const board=parentElement.querySelector('.board');
 const pos=Array.from(board.children,c=>c.scrollLeft);
 board.replaceChildren();
 board.className='board'+(data.dark?' night':'')+(data.motion?'':' static')+(data.dense?' dense':'')+(data.byStage?' stage-mode':'');
 board.style.gridTemplateColumns=`repeat(${data.lanes.length}, minmax(260px, 1fr))`;
 const node=(p,tag,label,cls)=>{
   const n=document.createElement(tag); if(cls)n.className=cls;
   n.textContent=label; p.append(n); return n;
 };
 for(const [i,lane] of data.lanes.entries()){
   const col=node(board,'section','','lane');
   col.style.setProperty('--accent',data.colors[lane.name]||'#53839b');
   const h=node(col,'header','','');node(h,'b',lane.name);node(h,'span',lane.count+' oportunidades');node(h,'strong',lane.total);
   const cards=node(col,'div','','cards');
   if(!lane.count)node(cards,'small','Sin oportunidades','empty');
   for(const x of lane.items){
      const card=node(cards,'article','','card');
      const head=node(card,'div','','card-head');
      const edit=node(head,'button',x.title,'edit');edit.title='Editar oportunidad';
      edit.onclick=()=>setTriggerValue('action',{id:x.id,edit:true});
      for(const [action,label,path] of [
        ['edit','Editar','M4 16L16 4Q18 2 20 4Q22 6 20 8L8 20L3 21ZM14 6L18 10'],
        ['delete','Eliminar','M3 6H21M9 6V3H15V6M6 6L7 21H17L18 6M10 10V17M14 10V17']
      ]){
        const button=node(head,'button','','tool '+action+'-tool');
        button.title=label+' oportunidad';
        button.setAttribute('aria-label',label+' '+x.title);
        button.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="'+path+'"/></svg>';
        button.onclick=()=>setTriggerValue('action',{id:x.id,[action]:true});
      }
      node(card,'small',x.client,'client');
      const details=node(card,'div','','details');
      node(details,'strong',x.amount);
      node(details,'span',x.prob+'% · '+x.quarter,'meta');
      if(x.alerta)node(card,'span',x.quarter==='Sin trimestre'?'Sin fecha de cierre':'Cierre atrasado','warning');
      const bar=node(card,'div','','track');
      node(bar,'div','','fill').style.width=x.prob+'%';
      const move=node(card,'select','','move');
      move.setAttribute('aria-label','Mover '+x.title);
      node(move,'option','Mover a…').value='';
      for(const stage of data.stages)if(stage!==x.stage)node(move,'option',stage);
      move.onchange=()=>{if(move.value)setTriggerValue('action',{id:x.id,stage:move.value});move.value=''};
   }
   col.scrollLeft=pos[i]||0;
 }
}

