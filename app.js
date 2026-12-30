'use strict';
const $ = selector => document.querySelector(selector);
const esc = value => String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const money = n => '$' + n.toLocaleString('en-US',{maximumFractionDigits:2});
const sum = (rows,calc=r=>r.amount) => rows.reduce((total,r)=>total+calc(r),0);
const today = '2026-12-30';
const date = day => new Date(day+'T12:00:00').toLocaleDateString('es-MX',{day:'numeric',month:'short',year:'numeric'});
const colors = ['#478bc0','#005d8a','#009b99','#684da8','#24925f','#ba553d'];
const stages = ['Prospección','Diagnóstico','Cotización','Negociación','Ganada','Perdida'];
const modules = {
  Pipeline:['Mueve una oportunidad de etapa y observa cómo cambia el pronóstico.','Oportunidad'],
  Inicio:['Consulta los indicadores y los próximos compromisos.','Tarea'],
  Clientes:['Abre una cuenta para consultar sus proyectos y su historial.','Cliente'],
  Bitácora:['Registra llamadas, visitas y acuerdos con cada cuenta.','Actividad'],
  Tareas:['Completa un seguimiento y revisa el registro en Bitácora.','Tarea'],
  Reportes:['Filtra la cartera y descarga el informe de oportunidades en CSV.','']
};
let seed,db,view='Pipeline',closed=false,timer;
const account = id => db.accounts.find(a=>a.id===id);
const project = id => db.deals.find(d=>d.id===id)?.title || '';
const title = r => account(r.account).company;
const normalize = s=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
function matches(r){
  const a=r.account?account(r.account):r;
  return normalize([a.company,a.person,a.email,project(r.deal),...Object.values(r)].join(' ')).includes(normalize($('#query').value.trim()));
}
const button = (label,act,id='',cls='')=>'<button class="'+cls+'" data-act="'+act+'" data-id="'+id+'">'+esc(label)+'</button>';
function notify(text){
  clearTimeout(timer);
  $('#toast').textContent=text;
  $('#toast').hidden=false;
  timer=setTimeout(()=>$('#toast').hidden=true,3200);
}
function navigate(name){
  view=name;
  $('#query').value='';
  $('nav').innerHTML=Object.keys(modules).map(m=>'<button data-act="nav" data-id="'+m+'" '+(m===view?'aria-current="page"':'')+'>'+m+'</button>').join('');
  $('h1').textContent=view==='Pipeline'?'Pipeline de ventas':view;
  $('#hint').textContent=modules[view][0];
  $('#cta').innerHTML=modules[view][1]?button('＋ '+modules[view][1],'add'):'';
  $('#tools').innerHTML=view==='Pipeline'?'<label><input type="checkbox" id="closed" '+(closed?'checked':'')+'> Mostrar cierres</label>':view==='Reportes'?button('Descargar CSV','csv'):'';
  render();
  window.scrollTo(0,0);
}
function metrics(items){
  $('#metrics').innerHTML=items.map(([label,n],i)=>'<div class="metric" style="--color:'+colors[i]+'">'+label+'<strong>'+esc(n)+'</strong></div>').join('');
}
function board(deals){
  return '<div class="board">'+stages.slice(0,closed?6:4).map((stage,i)=>{
    const rows=deals.filter(d=>d.stage===stage).sort((a,b)=>b.amount-a.amount);
    return '<div class="lane" style="--color:'+colors[i]+'"><h3>'+stage+'</h3><p>'+rows.length+' en etapa · '+money(sum(rows))+'</p>'+rows.map(d=>
      '<article>'+button(d.title,'edit',d.id,'link')+'<p>'+esc(title(d))+' · '+esc(account(d.account).person)+'</p><b>'+money(d.amount)+'</b><p>'+esc(d.category)+' · '+esc(d.quarter)+'</p><progress max="100" value="'+d.prob+'"></progress><p>'+d.prob+'% de probabilidad</p>'+button('Cambiar etapa →','edit',d.id)+'</article>'
    ).join('')+'</div>';
  }).join('')+'</div>';
}
function tasks(rows){
  return [...rows].sort((a,b)=>Number(!!a.done)-Number(!!b.done)||a.day.localeCompare(b.day)).map(t=>
    '<div class="row"><div><b>'+esc(t.title)+'</b><p>'+esc(title(t))+' · '+esc(project(t.deal))+'</p></div><span class="tag '+(!t.done&&t.day<today?'late':'')+'">'+(t.done?'Completada':date(t.day)+' · '+t.priority)+'</span>'+button(t.done?'Reabrir':'Completar','toggle',t.id)+'</div>'
  ).join('');
}
function logs(rows){
  return [...rows].sort((a,b)=>b.day.localeCompare(a.day)||b.id-a.id).map(l=>
    '<div class="row"><div><b>'+esc(l.action)+' · '+esc(title(l))+'</b><p>'+esc(l.note)+'</p></div><span class="muted">'+date(l.day)+'</span></div>'
  ).join('');
}
function render(){
  const deals=db.deals.filter(matches), open=deals.filter(d=>stages.indexOf(d.stage)<4);
  const pending=db.tasks.filter(t=>!t.done),clients=db.accounts.filter(matches),activities=db.logs.filter(matches);
  const won=deals.filter(d=>d.stage==='Ganada');
  metrics([['Pipeline abierto · USD',money(sum(open))],['Pronóstico · USD',money(sum(open,d=>d.amount*d.prob/100))],['Monto ganado · USD',money(sum(won))],['Oportunidades abiertas',open.length]]);
  let html='';
  switch(view){
    case 'Pipeline': html=board(deals);break;
    case 'Inicio': html='<h3>Agenda de seguimiento</h3>'+ (tasks(pending.filter(matches))||'<p>Sin pendientes para esta búsqueda.</p>');break;
    case 'Clientes':
      metrics([['Cuentas',clients.length],...['Cliente','Prospecto','Aliado'].map(type=>[type+'s',clients.filter(c=>c.type===type).length])]);
      html=clients.map(c=>'<div class="row"><div>'+button(c.company,'profile',c.id,'link')+'<p>'+esc(c.person)+' · '+esc(c.email)+'</p></div><span class="tag">'+c.type+'</span><span class="muted">'+esc(c.origin)+'</span></div>').join('');break;
    case 'Tareas':
      metrics([['Pendientes',pending.length],['Vencidas',pending.filter(t=>t.day<today).length],['Para hoy',pending.filter(t=>t.day===today).length],['Completadas',db.tasks.length-pending.length]]);
      html=tasks(db.tasks.filter(matches));break;
    case 'Bitácora':
      metrics([['Actividades',activities.length],['Cuentas',new Set(activities.map(l=>l.account)).size],['Días activos',new Set(activities.map(l=>l.day)).size],['Hoy',activities.filter(l=>l.day===today).length]]);
      html=logs(activities);break;
    case 'Reportes':
      html=deals.map(d=>'<div class="row"><div><b>'+esc(d.title)+'</b><p>'+esc(title(d))+'</p></div><span class="tag">'+d.stage+'</span><b>'+money(d.amount)+'</b></div>').join('');
  }
  $('#content').innerHTML=html||'<p>Sin resultados. Prueba otra búsqueda.</p>';
}
const input=(label,name,value='',type='text',extra='')=>'<label>'+label+'<input required maxlength="100" name="'+name+'" type="'+type+'" value="'+esc(value)+'" '+extra+'></label>';
const select=(label,name,options,current)=>'<label>'+label+'<select name="'+name+'">'+options.map(o=>{
  const [v,text]=Array.isArray(o)?o:[o,o];
  return '<option value="'+esc(v)+'" '+(v===current?'selected':'')+'>'+esc(text)+'</option>';
}).join('')+'</select></label>';
function modal(label,body,save){
  $('h2').textContent=label;
  $('#fields').innerHTML=body;
  $('form [type=submit]').hidden=!save;
  $('#cancel').textContent=save?'Cancelar':'Cerrar';
  $('form').onsubmit=e=>{
    e.preventDefault();
    if(!save)return;
    const values=Object.fromEntries(new FormData(e.target));
    for(const key in values) if(!values[key].trim()){e.target.elements[key].focus();return;}
    save(values);
    $('dialog').close();
    $('#query').value='';
    render();
  };
  $('dialog').showModal();
}
function editor(kind,d={}){
  const accounts=d.id?'<p>'+esc(title(d))+'</p>':select('Cuenta','account',db.accounts.map(a=>[a.id,a.company]),d.account);
  let body;
  if(kind==='Cliente')body=input('Empresa','company')+input('Contacto','person')+input('Correo ficticio','email','','email')+select('Tipo','type',['Prospecto','Cliente','Aliado']);
  if(kind==='Oportunidad')body=accounts+input('Proyecto','title',d.title)+select('Etapa','stage',stages,d.stage)+input('Monto en USD','amount',d.amount,'number','min="0.01" max="999999999" step="0.01"')+select('Categoría','category',['General','Productos','Servicios','Consultoría','Suscripciones'],d.category);
  if(kind==='Tarea')body=accounts+input('Seguimiento','title')+input('Fecha límite','day',today,'date')+select('Prioridad','priority',['Media','Alta','Baja']);
  if(kind==='Actividad')body=accounts+select('Acción','action',['Llamada','Correo electrónico','Visita','Reunión','Seguimiento'])+input('Notas','note');
  modal(d.id?'Editar oportunidad':kind,body,v=>{
    if(v.account)v.account=Number(v.account);
    if(kind==='Cliente')db.accounts.unshift({...v,id:db.accounts.length+1,origin:'Demo'});
    if(kind==='Oportunidad'){
      Object.assign(d,v,{amount:Number(v.amount),prob:[10,30,50,75,100,0][stages.indexOf(v.stage)],quarter:d.quarter||'2027-Q1'});
      if(!d.id)db.deals.push({...d,id:db.deals.length+1});
      if(stages.indexOf(d.stage)>3){closed=true;$('#closed').checked=true;}
    }
    if(kind==='Tarea')db.tasks.push({...v,id:db.tasks.length+1});
    if(kind==='Actividad')db.logs.push({...v,id:db.logs.length+1,day:today});
    notify('Cambios guardados en esta demo');
  });
}
function exportCsv(){
  const field=v=>'"'+String(v).replace(/^[\s]*[=+@-]/,"'$&").replaceAll('"','""')+'"';
  const rows=[['Cuenta','Proyecto','Etapa','USD','Probabilidad (%)'],...db.deals.filter(matches).map(d=>[title(d),d.title,d.stage,d.amount,d.prob])];
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob(['\ufeff'+rows.map(r=>r.map(field).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
  a.download='oportunidades-demo.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
document.addEventListener('click',e=>{
  const target=e.target.closest('[data-act]');
  if(!target)return;
  const {act,id}=target.dataset;
  if(act==='nav')navigate(id);
  if(act==='edit')editor('Oportunidad',db.deals.find(d=>d.id===+id));
  if(act==='add')editor(modules[view][1]);
  if(act==='csv')exportCsv();
  if(act==='profile'){
    const c=account(+id);
    modal(c.company,'<p>'+esc(c.person)+' · '+esc(c.email)+'</p><h3>Proyectos</h3>'+db.deals.filter(d=>d.account===c.id).map(d=>'<p>'+esc(d.title)+' · '+d.stage+'</p>').join('')+'<h3>Historial</h3>'+logs(db.logs.filter(l=>l.account===c.id)));
  }
  if(act==='toggle'){
    const t=db.tasks.find(t=>t.id===+id);
    t.done=!t.done;
    if(t.done&&!t.logged){
      db.logs.push({id:db.logs.length+1,day:today,account:t.account,deal:t.deal,action:'Tarea completada',note:t.title});
      t.logged=true;
    }
    render();notify(t.done?'Seguimiento registrado en Bitácora':'Tarea reabierta');
  }
});
$('#cancel').onclick=()=>$('dialog').close();
$('#query').oninput=render;
$('#tools').onchange=()=>{closed=$('#closed').checked;render();};
$('#reset').onclick=()=>{
  if(confirm('¿Descartar tus cambios y restaurar los datos de ejemplo?')){
    db=structuredClone(seed);closed=false;navigate('Pipeline');notify('Demo reiniciada');
  }
};
fetch('./data.json').then(r=>r.json()).then(data=>{
  seed=data;db=structuredClone(seed);navigate(view);
}).catch(()=>$('#hint').textContent='No se pudo cargar la demo. Recarga la página.');


