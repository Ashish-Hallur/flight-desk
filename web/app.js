const $ = id => document.getElementById(id);
const form = $('trip');
const endpoints = ['origin','destination'];
const places = {}, timers = {};
let seq = 0, current, active, model, queue = Promise.resolve();
const sources = {NWS:'Hourly weather',AWC:'Terminal forecast',FAA:'Airport status'};
const states = {ok:'Covered',partial:'Partial',failure:'Request failed',stale:'Stale',outside:'Outside forecast window',unavailable:'Unavailable',elapsed:'Elapsed'};
const utc = t => t ? t.slice(0,16).replace('T',' ')+' UTC' : 'not supplied';
const clock = () => $('clock').textContent = new Date().toISOString().slice(11,16)+' UTC';
clock(); setInterval(clock,15000);

function el(tag,content,cls){
  const node=document.createElement(tag);
  if(content!==undefined) node.textContent=content;
  if(cls) node.className=cls;
  return node;
}
function status(text,ready=false){
  $('engine').textContent=text;
  $('lamp').classList.toggle('ready',ready);
}
async function api(path,body,signal){
  const options=body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{};
  const response=await fetch('/api/'+path,{...options,signal});
  const payload=await response.json();
  if(!response.ok) throw Error(payload.error||'Try again shortly.');
  return payload;
}
function timeout(promise,ms){
  let timer;
  const limit=new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('Timed out')),ms)});
  return Promise.race([promise,limit]).finally(()=>clearTimeout(timer));
}
function browserModel(){
  if(!model){
    status('Loading local AI…');
    model=timeout(import('/inference.js').then(async m=>{
      await m.prepare();
      return m;
    }),65000).then(m=>{status('Local AI ready',true);return m}).catch(()=>{
      status('AI unavailable');return null;
    });
  }
  return model;
}
api('health').then(h=>{
  if(h.nativeReady) status('Local AI ready',true);
  else if(h.browserWeights) browserModel();
  else status('AI unavailable');
}).catch(()=>status('Server offline'));

function tell(text){
  $('message').textContent=text;
  $('message').hidden=!text;
}
function progress(text){
  $('progress').hidden=!text;
  $('progress').querySelector('span').textContent=text;
}
function invalidate(){
  seq++;
  active?.abort();
  current=null;
  $('copy').disabled=true;
  $('results').hidden=true;
  $('welcome').hidden=false;
  $('state').textContent='Ready';
  progress(''); tell('');
}
function dates(){
  const d=$('date').value;
  let arrival=d;
  if(d && $('nextDay').checked){
    const next=new Date(d+'T00:00:00Z');
    next.setUTCDate(next.getUTCDate()+1);
    arrival=next.toISOString().slice(0,10);
  }
  $('depZone').textContent=[d,places.origin?.tz||'Origin local'].filter(Boolean).join(' · ');
  $('arrZone').textContent=[arrival,places.destination?.tz||'Destination local'].filter(Boolean).join(' · ');
  const a=places.origin;
  $('date').min=a?.today||'';
  $('date').max=a?.last||'';
  $('dateInfo').textContent=a ? a.today+' to '+a.last+' · '+a.tz : 'Today through six days ahead';
}
async function lookup(id,force=false){
  clearTimeout(timers[id]);
  const input=$(id), code=input.value.trim().toUpperCase();
  const info=$(id==='origin'?'fromInfo':'toInfo');
  delete places[id];
  dates();
  info.className='';
  info.textContent='IATA or ICAO code';
  if(!force && code.length<3) return false;
  try{
    const a=await api('airports?code='+encodeURIComponent(code));
    if(input.value.trim().toUpperCase()!==code) return false;
    places[id]=a;
    info.textContent=a.name+' · '+a.tz;
    dates();
    return true;
  }catch(err){
    if(input.value.trim().toUpperCase()===code){
      info.className='invalid';info.textContent=err.message;
    }
    return false;
  }
}
for(const id of endpoints){
  $(id).oninput=()=>{
    clearTimeout(timers[id]);delete places[id];dates();
    timers[id]=setTimeout(()=>lookup(id),250);
  };
  $(id).onblur=()=>{$(id).value=$(id).value.trim().toUpperCase();lookup(id)};
}
form.oninput=()=>{invalidate();dates()};
$('reset').onclick=()=>{
  form.reset();invalidate();$('timing').open=false;
  endpoints.forEach(id=>lookup(id));$('origin').focus();
};
$('swapBtn').onclick=()=>{
  invalidate();
  const first=$('origin').value;
  $('origin').value=$('destination').value;$('destination').value=first;
  endpoints.forEach(id=>lookup(id));
};
$('help').onclick=()=>$('about').showModal();
$('expand').onclick=()=>{
  const wide=$('desk').classList.toggle('wide');
  $('expand').setAttribute('aria-label',wide?'Restore window':'Expand window');
};
$('demo').onclick=async()=>{
  form.reset();invalidate();$('timing').open=false;
  const rev=seq;
  $('origin').value='JFK';$('destination').value='SFO';
  if(await lookup('origin',true) && rev===seq){
    $('date').value=places.origin.tomorrow;
    form.requestSubmit();
  }
};
async function runModel(res,rev){
  const m=await browserModel();
  if(!m||rev!==seq) return;
  let spec=res.inference;
  for(let n=0;n<2 && spec && rev===seq;n++){
    let proposal=null;
    try{proposal=JSON.parse(await m.infer(spec))}catch{}
    if(rev!==seq) return;
    const check=await api('brief',{token:spec.token,proposal,retry:n===1});
    if(check.briefing) res.briefing=check.briefing;
    spec=check.inference;
  }
}
form.onsubmit=async event=>{
  event.preventDefault();invalidate();
  const rev=seq;
  active=new AbortController();
  const signal=active.signal;
  const fields=Object.fromEntries(new FormData(form));
  fields.nextDay=$('nextDay').checked;
  try{
    const resolved=await Promise.all(endpoints.map(id=>lookup(id,true)));
    if(rev!==seq) return;
    if(resolved.includes(false)){$(endpoints[resolved.indexOf(false)]).focus();return}
    if(!fields.date){$('date').focus();tell('Choose a departure date.');return}
    $('state').textContent='Checking three sources…';
    progress('Checking weather and FAA programs…');
    const res=await api('assess',fields,signal);
    if(rev!==seq) return;
    if(res.inference){
      progress('Evidence ready. Preparing your briefing on this computer…');
      $('state').textContent='Local AI briefing…';
      queue=queue.catch(()=>{}).then(()=>runModel(res,rev));
      try{await timeout(queue,65000)}catch{status('AI unavailable')}
    }
    if(rev!==seq) return;
    current=res;
    render(res);
    $('state').textContent='Assessed · '+utc(res.assessed);
    $('copy').disabled=false;
    $('results').focus({preventScroll:true});
    $('results').scrollIntoView({block:'nearest'});
  }catch(err){
    if(rev!==seq) return;
    tell(err.message==='Failed to fetch'?'Cannot reach Flight Desk. Check that Start.cmd is running and retry.':err.message);
    $('state').textContent='Check trip and retry';
  }finally{if(rev===seq)progress('')}
};
function tag(text,style=''){return el('span',text,'tag '+style)}
function panel(name){
  const node=el('article',undefined,'panel');
  node.append(el('h3',name));
  return node;
}
function record(e){
  const node=el('div',undefined,'record');
  node.append(el('strong',e.id+' · '+e.source+' · '+e.condition),el('small',e.when+' · '+e.relevance+(e.direction?' · '+e.direction:'')),el('p',e.facts));
  return node;
}
function ranked(res){
  return res.briefing.ranked.map(([id])=>res.findings.find(f=>f.id===id));
}
function finding(f){
  return f.airport+' · '+(f.conditional?'Conditional · ':'')+f.condition+' ['+f.ids.join(', ')+']';
}
function render(res){
  const out=$('results'),b=res.briefing;
  out.replaceChildren();
  $('welcome').hidden=true;out.hidden=false;
  const style=res.status.startsWith('Disruption')?'alert':res.status.startsWith('Potential')?'warn':res.status.startsWith('No material')?'clear':'';
  const box=el('article',undefined,'verdict '+style);
  const head=el('div',undefined,'heading');
  head.append(el('strong',res.trip.map(a=>a.code).join(' → ')+'  ·  '+res.trip[0].day),tag(b.ai?'Local AI briefing':'AI briefing unavailable · rules only',b.ai?'clear':'warn'));
  box.append(head,el('h2',res.status),el('p',b.guidance,'guidance'),el('p',b.why));
  if(b.ranked.length){
    const list=el('ol',undefined,'ranks');
    for(const f of ranked(res)){
      const li=el('li',finding(f));
      const evidence=res.evidence.find(e=>e.id===f.ids[0]);
      li.append(el('small',evidence.when+' · '+evidence.facts));
      list.append(li);
    }
    box.append(list);
  }
  if(res.gaps.length) box.append(el('div',res.gaps.join('  •  '),'gap'));
  box.append(el('small','FAA programs describe airport conditions. Check your airline for flight-specific information.'));
  const button=el('button','Copy briefing');
  button.onclick=copy;box.append(button);
  const twins=el('div',undefined,'twins');
  for(const a of res.trip){
    const p=panel(a.role+' · '+a.code);
    const inner=el('div',undefined,'inner');
    inner.append(el('strong',a.name),el('small',a.label+' · '+a.tz),el('p',a.window));
    if(a.remaining) inner.append(el('small','Remaining from '+a.remaining));
    const fs=res.findings.filter(f=>f.airport===a.code);
    const rows=res.evidence.filter(e=>e.airport===a.code);
    const shown=new Set();
    if(!fs.length) inner.append(el('p',a.passed?'Time passed. Excluded from screening.':'No matched screening flags. See coverage below.'));
    for(const f of fs){
      const details=el('details');
      details.open=fs.length<=2;
      details.append(el('summary',finding(f)));
      for(const id of f.ids){
        shown.add(id);
        details.append(record(rows.find(e=>e.id===id)));
      }
      if(f.related.length) details.append(el('small','Related weather: '+f.related.join(', ')));
      inner.append(details);
    }
    for(const e of rows.filter(e=>e.source==='FAA'&&!shown.has(e.id))) inner.append(record(e));
    const context=rows.filter(e=>e.source!=='FAA'&&!shown.has(e.id));
    if(context.length){
      const details=el('details');
      details.append(el('summary','Weather context ('+context.length+')'));
      context.forEach(e=>details.append(record(e)));inner.append(details);
    }
    p.append(inner);twins.append(p);
  }
  const coverage=panel('Sources & coverage · '+utc(res.assessed));
  for(const c of res.coverage){
    const d=el('details',undefined,'source');
    const summary=el('summary',c.airport+' · '+c.source+' · '+sources[c.source]);
    summary.append(tag(states[c.state],c.state==='ok'?'clear':c.state==='elapsed'?'':'warn'));
    const showTafSpan=c.source==='AWC' && c.span && ['partial','outside'].includes(c.state);
    summary.append(el('small',showTafSpan?'TAF valid: '+c.span:(c.cached?'Cached':'Fetched')+' '+utc(c.fetched)));
    d.append(summary,el('p',c.note||'Forecast periods cover this window.'),el('small','Source update: '+utc(c.updated)));
    if(showTafSpan) d.append(el('small',(c.cached?'Cached':'Fetched')+' '+utc(c.fetched)));
    else if(c.span) d.append(el('small','Forecast span: '+c.span));
    for(const gap of c.gaps) d.append(el('p','Uncovered: '+gap));
    if(c.raw)d.append(el('pre',c.raw));
    const link=el('a','Inspect '+c.source+' data ↗');
    link.href=c.url;link.target='_blank';link.rel='noopener noreferrer';
    d.append(link);coverage.append(d);
  }
  out.append(box,twins,coverage);
}
function report(res){
  const lines=['Flight Desk | '+res.trip.map(a=>a.code).join(' → ')+' | '+utc(res.assessed),res.status];
  for(const a of res.trip) lines.push(a.role+' · '+a.code+' · '+a.window+' · '+a.label+(a.remaining?' from '+a.remaining:''));
  const b=res.briefing;
  lines.push((b.ai?'Local AI':'AI briefing unavailable · rules')+' — '+b.guidance+' '+b.why);
  for(const f of ranked(res)){
    lines.push(finding(f));
    const e=res.evidence.find(e=>e.id===f.ids[0]);
    lines.push(e.source+' '+e.when+' · '+e.facts);
  }
  if(res.findings.length>b.ranked.length) lines.push('Top findings only. Review all flags in Flight Desk.');
  lines.push(...res.gaps,'FAA reports airport conditions at the listed source update time.');
  for(const c of res.coverage) lines.push(c.airport+' '+c.source+' · '+states[c.state]+' · '+utc(c.fetched)+' '+c.url,...c.gaps.map(g=>'Uncovered: '+g));
  return lines.join('\n');
}
async function copy(){
  if(!current)return;
  const text=report(current);
  try{
    await navigator.clipboard.writeText(text);
    $('state').textContent='Briefing copied';
    const btn=$('results').querySelector('button');
    btn.textContent='Copied!';
    setTimeout(()=>btn.textContent='Copy briefing',2000);
  }catch{
    tell('Clipboard blocked. Select and copy this briefing.');
    const ta=el('textarea',text);ta.rows=6;
    $('message').append(ta);ta.focus();ta.select();
  }
}
$('copy').onclick=copy;
