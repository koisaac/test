"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value??'').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(v,n=0)=>v==null||!Number.isFinite(v)?'—':v.toLocaleString('ko-KR',{minimumFractionDigits:n,maximumFractionDigits:n});
const celsius=k=>k==null?null:k-273.15;
const cities={atlanta:"애틀랜타",denver:"덴버",minneapolis:"미니애폴리스",phoenix:"피닉스",singapore:"싱가포르",fairbanks:"페어뱅크스"};
const modes={work:'업무',night:'야간',holiday:'휴일',recovery:'복귀'};
const title=c=>cities[c.city]?`${cities[c.city]} · 기간 ${c.period}`:c.name;
const statusOf=c=>c.done?'완료':c.saved?'일부 저장':'대기';
const values=(cases,key)=>cases.map(c=>c[key]).filter(Number.isFinite);
const sum=a=>a.reduce((x,y)=>x+y,0);
const avg=a=>a.length?sum(a)/a.length:null;
const measure=(c,k)=>c[k]==null?null:k==='avg_zone_temp'?celsius(c[k]):k==='occupied_violation_zone_minutes'?c[k]/60:c[k];
const precision={avg_reward:4,total_energy_kwh:0,occupied_violation_zone_minutes:1,avg_zone_temp:1,avg_policy_ms:2};
const dot=color=>`<i class="dot" style="background:${color}"></i>`;
const icons=['M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 17l2 2 5-6','M3 13h4l3-9 4 16 3-10 2 3h3','M13 2L4 14h7l-1 8 10-13h-8z','M9 14V6a3 3 0 016 0v8a5 5 0 11-6 0zM12 9v9'];
const icon=i=>`<span class="icon"><svg width="19" height="19" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round" stroke-linecap="round"><path d="${icons[i]}"/></svg></span>`;
let catalog, group, selected, points=[], groupIndex=0, loadID=0, detailID=0, mode="temp", cursor=0, start=0, end=0, hover=-1, detail, detailTimer, sortKey='period', ascending=true, rows=[], loading=false;
const canvas=$('canvas'),ctx=canvas.getContext('2d');
const api=async url=>{const r=await fetch(url,{cache:'no-store'});const body=await r.json();if(!r.ok)throw Error(body.error);return body};
function params(){return new URLSearchParams({run:group.run,building:group.building,policy:group.policy,name:selected.name,count:selected.saved,step:cursor})}
function error(message){$('error').textContent=message;$('error').hidden=!message}
function groupKey(g){return [g.run,g.policy,g.building].join('/')}
function stats(){
 const all=group.cases,done=all.filter(c=>c.done),n=done.length;
 const saved=sum(values(all,'saved')),total=sum(values(all,'size')),p=total?saved/total*100:0;
 const reward=done.filter(c=>c.total_reward!=null),mean=sum(values(reward,'total_reward'))/sum(values(reward,'saved'));
 const energy=avg(values(done,'total_energy_kwh')),v=avg(values(done,'occupied_violation_zone_minutes'));
 $('sub').textContent=`${group.building}   /   ${group.policy}   ·   ${fmt(saved)} / ${fmt(total)} 스텝 저장`;
 const cards=[
 ['완료 시나리오',fmt(n),'/ '+all.length,`<div class="bar"><b style="width:${Math.min(100,p)}%"></b></div><small>전체 스텝의 ${fmt(p,1)}% 저장</small>`],
 ['스텝당 평균 보상',fmt(mean,5),'',`<small>완료 시나리오 전체 스텝 기준</small>`],
 ['평균 에너지 사용량',fmt(energy),'kWh','<small>완료 시나리오당 전기 + 가스</small>'],
 ['평균 재실 온도 이탈',fmt(v==null?null:v/60,1),'구역·h','<small>완료 시나리오당 구역 시간 합계</small>']];
 $('stats').innerHTML=cards.map(([label,value,unit,extra],i)=>`<div class="stat"><div>${label}</div>${icon(i)}<strong>${value} <small>${unit}</small></strong>${extra}</div>`).join('');
}
function matrix(){
 const key=$('metric').value,all=group.cases,cs=[...new Set(all.map(c=>c.city))].sort(),ps=[...new Set(all.map(c=>c.period))].sort((a,b)=>a-b);
 const nums=all.filter(c=>c.done).map(c=>measure(c,key)).filter(Number.isFinite),low=Math.min(...nums),high=Math.max(...nums);
 const grid=$('matrix');grid.style.gridTemplateColumns=`86px repeat(${ps.length},minmax(50px,1fr))`;
 let html='<span></span>'+ps.map(p=>`<span class="col">기간 ${p}</span>`).join('');
 for(const city of cs){
  html+=`<span class="city">${esc(cities[city]||city)}</span>`;
  for(const p of ps){
   const c=all.find(x=>x.city===city&&x.period===p);
   if(!c){html+='<span></span>';continue}
   const v=measure(c,key),t=high===low?.62:(v-low)/(high-low);
   const rgb=[224,245,239].map((n,i)=>Math.round(n+([8,89,94][i]-n)*t));
   const style=c.done&&v!=null?`background:rgb(${rgb});color:${t>.6?'white':'#103a42'}`:'';
   const label=c.done?fmt(v,precision[key]):c.saved?fmt(100*c.saved/c.size,1)+'%':'—';
   const note=title(c)+' · '+statusOf(c)+' · '+(c.done?label:fmt(c.saved)+' 스텝');
   html+=`<button style="${style}" class="cell ${c.done?'':c.saved?'saved':'pending'} ${selected===c?'selected':''}" data-case="${all.indexOf(c)}" title="${esc(note)}" aria-label="${esc(note)}" aria-pressed="${selected===c}" ${!c.done&&!c.saved?'disabled':''}>${label}</button>`;
  }
 }
 grid.innerHTML=html;
 $('scale').innerHTML=nums.length?`낮음 ${fmt(low,precision[key])}<i class="gradient"></i>${fmt(high,precision[key])} 높음`:'완료 기록 없음';
 $('statuses').innerHTML=`${dot('#83ade5')}일부 저장 (%) &nbsp; ${dot('#d9e3e8')}대기`;
}
function focus(){
 const c=selected,energy=c.total_energy_kwh,percent=energy?c.electricity_kwh/energy*100:0;
 const metrics=[['평균 보상',fmt(c.avg_reward,5)],['누적 보상',fmt(c.total_reward,3)],['평균 실내 온도',fmt(celsius(c.avg_zone_temp),2)+' °C'],['재실 온도 이탈',fmt(measure(c,'occupied_violation_zone_minutes'),1)+' 구역·h']];
 $('focus').innerHTML=`<div><div class="flex"><span class="label">선택한 시나리오</span><span class="pill ${c.done?'':'saved'}">${statusOf(c)}</span></div>
 <h2>${esc(title(c))}</h2><p class="sub">${esc((c.start||'').slice(0,10))} ${c.start?'시작 · ':''}${fmt(c.saved)} 스텝</p></div>
 <div><span class="label">총 에너지 사용량</span><strong class="big">${fmt(energy,1)} <small>kWh</small></strong>
 <div class="bar"><b style="width:${percent}%"></b><span style="width:${energy?100-percent:0}%"></span></div>
 <div class="energy"><div>${dot('#12a792')}전기 (kWh)<b>${fmt(c.electricity_kwh,1)}</b></div><div>${dot('#5875bf')}천연가스 (kWh)<b>${fmt(c.natural_gas_kwh,1)}</b></div></div></div>
 ${c.done?'<dl>'+metrics.map(m=>`<dt>${m[0]}</dt><dd>${m[1]}</dd>`).join('')+'</dl>':'<p class="sub">전체 요약은 완료 후 표시합니다. 저장된 스텝의 기록은 아래 그래프에서 확인하세요.</p>'}`;
 $('caption').textContent=title(c);
}
const columns=[['name','시나리오'],['period','기간'],['status','상태'],['saved','저장 스텝'],['avg_reward','평균 보상'],['total_energy_kwh','에너지 (kWh)'],['avg_zone_temp','실내 (°C)'],['occupied_violation_zone_minutes','재실 이탈 (구역·h)'],['avg_policy_ms','정책 (ms)']];
function cell(c,k){return k==='status'?statusOf(c):measure(c,k)}
function results(){
 rows=group.cases.filter(c=>(!$('city').value||c.city===$('city').value)&&(!$('state').value||statusOf(c)===$('state').value));
 rows.sort((a,b)=>{const x=cell(a,sortKey),y=cell(b,sortKey);if(x==null||y==null)return (x==null)-(y==null);
 return (ascending?1:-1)*(typeof x==='string'?x.localeCompare(y):x-y)});
 const heading=columns.map(([k,label])=>`<th><button data-sort="${k}">${label} ${sortKey===k?(ascending?'↑':'↓'):'↕'}</button></th>`).join('');
 const data=rows.map(c=>`<tr class="${c===selected?'chosen':''}">`+columns.map(([k])=>{
 const v=cell(c,k);
 return '<td>'+(k==='name'?`<button data-case="${group.cases.indexOf(c)}" ${!c.saved?'disabled':''}>${esc(v)}</button>`:typeof v==='number'?fmt(v,precision[k]??0):esc(v??'—'))+'</td>'}).join('')+'</tr>').join('');
 $('results').innerHTML=`<table><thead><tr>${heading}</tr></thead><tbody>${data}</tbody></table>`+(rows.length?'':'<p>해당 조건의 시나리오가 없습니다.</p>');
 $('download').disabled=!rows.length;
}
function download(){
 const quote=v=>'"'+String(v??'').replaceAll('"','""')+'"';
 const content=[columns.map(c=>c[1]),...rows.map(c=>columns.map(([k])=>cell(c,k)))].map(r=>r.map(quote).join(',')).join('\r\n');
 saveCSV(content,group.run+'_'+group.policy+'.csv')
}
function saveCSV(content,filename){
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\uFEFF',content],{type:'text/csv;charset=utf-8'}));a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}


const charts={
 rooms:[],
 temp:[['실내 평균 (제어 후)','°C','#068879',p=>celsius(p[2])],['외기','°C','#ec9552',p=>celsius(p[3])]],
 energy:[['전기','kWh','#0b9d88',p=>p[4]],['천연가스','kWh','#5875bf',p=>p[5]]],
 reward:[['스텝 보상','','#6158b5',p=>p[6]]],
 people:[['재실 인원','명','#0b8c90',p=>p[7]]],
 violation:[['재실 온도 이탈','구역·분','#ca7142',p=>p[8]]]
};
let rooms=null,phase=1,picks=[],roomLoading=false;
const palette=['#00796f','#5748bd','#cb572b','#226bbb'];
const roomValue=(i,k,state=phase)=>{
 const value=rooms.frames[i][state][k];
 return value==null?null:value/100
};
const stampOf=i=>points[i][mode==='rooms'&&phase?10:0]||points[i][0];
const time=i=>stampOf(i).replace('T',' ');
const thermalStops=[[96,153,239],[119,216,236],[169,232,204],[255,207,112],[255,128,97]];
function roomColor(v){
 if(v==null)return '#e5eaed';
 const pos=Math.max(0,Math.min(4,(v-16)/3)),i=Math.min(3,Math.floor(pos));
 return 'rgb('+thermalStops[i].map((n,j)=>Math.round(n+(thermalStops[i+1][j]-n)*(pos-i))).join(',')+')'
}

let mapRooms=[],view='all',inspected=-1,playTimer=null;
function buildPlan(){
 const floors=rooms.floors||[];
 mapRooms=[];inspected=-1;
 $('roomHover').textContent='';
 $('floorTabs').hidden=!floors.length;
 $('floorTabs').innerHTML='<button data-view="all">전체 평면도</button>'+
  floors.map((_,i)=>`<button data-view="${i}">${i+1}층</button>`).join('')+
  '<button data-view="grid">온도표</button>';
 $('floorMaps').innerHTML=floors.map((f,i)=>{
  const shapes=f.rooms.map(r=>{
   const k=rooms.names.indexOf(r.name),size=r.size;
   return `<g data-room="${k}" role="button" tabindex="0">
    <path d="${esc(r.path)}" shape-rendering="crispEdges"/>
    <circle cx="${r.x}" cy="${r.y-size*.51}" r="${size*.60}"/>
    <text class="roomNum" text-anchor="middle" x="${r.x}" y="${r.y-size*.27}" font-size="${size*.74}">${esc(r.name.slice(5))}</text>
    <text text-anchor="middle" x="${r.x}" y="${r.y+size*.83}" font-size="${size}"></text>
   </g>`
  }).join('');
  return `<figure class="floor"><figcaption>${i+1}층 <small>${f.rooms.length}개 방</small></figcaption>
   <svg viewBox="0 0 ${f.width} ${f.height}" aria-label="${i+1}층 온도 평면도">
    <path d="${esc(f.walls)}" fill="#294756"/>
    ${shapes}
   </svg></figure>`
 }).join('');
 $('floorMaps').querySelectorAll('g').forEach(g=>{mapRooms[+g.dataset.room]=g});
 if(view!=='grid'&&view!=='all'&&!floors[+view])view='all';
 displayFloor()
}
function displayFloor(){
 inspected=-1;$('roomHover').textContent='';
 const grid=!mapRooms.length||view==='grid';
 $('roomGrid').hidden=!grid;$('floorMaps').hidden=grid;
 $('floorTabs').querySelectorAll('button').forEach(b=>b.classList.toggle('active',view===b.dataset.view));
 Array.from($('floorMaps').children).forEach((f,i)=>{f.hidden=view!=='all'&&+view!==i});
 $('mapNote').textContent=(!mapRooms.length?'일치하는 평면도가 없어 온도표를 표시합니다. ':grid?'':'윗줄은 방 번호, 아랫줄은 온도(°C)입니다. ')+'방을 누르면 아래 그래프에서 최대 4개까지 비교할 수 있습니다.'
}
function paintRoom(k,v,color,index){
 const g=mapRooms[k];
 if(!g)return;
 g.firstElementChild.setAttribute('fill',color);
 g.lastElementChild.textContent=v==null?'—':v.toFixed(1);
 g.style.setProperty('--pick',palette[index]||'#21394b');
 g.setAttribute('aria-pressed',String(index>=0));
 g.setAttribute('aria-label',rooms.names[k]+' '+fmt(v,2)+' °C')
}
function showInspection(k){
 inspected=k;
 $('roomHover').textContent=k<0?'':$('roomGrid').children[k].title
}
$('floorTabs').onclick=e=>{
 if(e.target.dataset.view==null)return;
 view=e.target.dataset.view;displayFloor();showComfort()
};
$('floorMaps').onpointerover=$('floorMaps').onfocusin=e=>{
 const g=e.target.closest('[data-room]');showInspection(g?+g.dataset.room:-1)
};
$('floorMaps').onpointerleave=$('floorMaps').onfocusout=()=>showInspection(-1);
$('floorMaps').onkeydown=e=>{
 if(e.key==='Enter'||e.key===' '){e.preventDefault();toggleRoom(e)}
};
function stopPlay(){
 if(playTimer===null)return;
 clearInterval(playTimer);playTimer=null;
 $('play').textContent='▶ 재생';
 requestDetails()
}
function play(){
 if(!rooms||mode!=='rooms'||points.length<2)return;
 if(cursor===points.length-1)chooseStep(0);
 $('play').textContent='Ⅱ 일시정지';
 clearTimeout(detailTimer);detailID++;
 if(!$('panel').hidden)$('record').textContent='일시정지하면 해당 스텝의 상세 기록이 표시됩니다.';
 playTimer=setInterval(()=>{
  chooseStep(cursor+1,true);
  if(cursor===points.length-1)stopPlay()
 },1000/Number($('speed').value))
}
$('play').onclick=()=>playTimer===null?play():stopPlay();
$('speed').onchange=()=>{if(playTimer!==null){stopPlay();play()}};
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopPlay()});
async function unpack(input){
 const bytes=Uint8Array.from(atob(input),c=>c.charCodeAt(0));
 const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
 return new Response(stream).json()
}
async function loadRooms(){
 if(rooms||roomLoading||!points.length)return;
 const id=loadID;
 roomLoading=true;
 $('roomStatus').textContent='방별 온도를 불러오는 중…';
 try{
  const payload=snapshot?(selected.packedRooms?await unpack(selected.packedRooms):null):await api('/api/rooms?'+params());
  if(id!==loadID)return;
  if(!payload||!payload.names.length||payload.frames.length!==points.length)throw Error('방별 온도 기록이 없습니다.');
  if(!points.every(p=>p[10]))throw Error('제어 후 시각 기록이 없습니다.');
  rooms=payload;
  picks=picks.filter(name=>rooms.names.includes(name));
  if(!picks.length)picks=[rooms.names[0]];
  $('roomGrid').innerHTML=rooms.names.map((name,k)=>'<button data-room="'+k+'"><span>'+esc(name)+'</span><b></b></button>').join('');
  buildPlan();
  $('roomStatus').textContent='';
  if(mode==='rooms')chooseStep(cursor)
 }catch(e){
  if(id===loadID)$('roomStatus').textContent='방별 온도를 표시할 수 없습니다. '+e.message
 }finally{if(id===loadID)roomLoading=false}
}
// Index 0 is the initial state. Each following entry is a step's end time.
function comfortAt(i,name){
 const entry=rooms?.comfort?.[i+phase];
 return Array.isArray(entry)?entry:entry?.[name]??null
}
function formatBand(pair){
 return pair?fmt(pair[0],2)+' – '+fmt(pair[1],2)+' °C':'기록 없음'
}
function showComfort(){
 const current=rooms.comfort?.[cursor+phase],common=Array.isArray(current);
 const pair=comfortAt(cursor,picks[0]);
 $('comfortRange').textContent=formatBand(pair);
 $('comfortNote').textContent=common?'난방 하한 · 냉방 상한':current?picks[0]+' 기준 · 방마다 다름':'';
 const counts=$('comfortCounts');
 if(!current){counts.textContent='';return}
 let below=0,within=0,above=0,unknown=0;
 const floor=rooms.floors?.[+view];
 const visible=floor?new Set(floor.rooms.map(r=>r.name)):null;
 rooms.names.forEach((name,k)=>{
  if(visible&&!visible.has(name))return;
  const v=roomValue(cursor,k),bounds=comfortAt(cursor,name);
  if(v==null||!bounds)unknown++;
  else if(v<bounds[0])below++;
  else if(v>bounds[1])above++;
  else within++
 });
 counts.innerHTML='<small>'+(floor?(+view+1)+'층':'전체')+' · 온도표 기준</small>'+
  '<span>하한 미만<b class="below">'+below+'실</b></span>'+
  '<span>범위 내<b>'+within+'실</b></span>'+
  '<span>상한 초과<b class="above">'+above+'실</b></span>'+
  (unknown?'<span>미확인 '+unknown+'실</span>':'')
}
function drawComfortBand(x,y,right){
 // Merge adjacent identical intervals to avoid seams when showing a full month.
 ctx.save();
 ctx.fillStyle='#d8f4ea';ctx.strokeStyle='#299a81';ctx.lineWidth=1;ctx.setLineDash([4,3]);
 for(let a=start;a<end;){
  const pair=comfortAt(a,picks[0]);
  if(!pair){a++;continue}
  let b=a+1;
  while(b<end){
   const next=comfortAt(b,picks[0]);
   if(!next||next[0]!==pair[0]||next[1]!==pair[1])break;
   b++
  }
  const left=a===start?L:x(a-.5),stop=b===end?right:x(b-.5);
  const top=y(pair[1]),bottom=y(pair[0]);
  ctx.fillRect(left,top,stop-left,bottom-top);
  ctx.beginPath();ctx.moveTo(left,top);ctx.lineTo(stop,top);ctx.moveTo(left,bottom);ctx.lineTo(stop,bottom);ctx.stroke();
  a=b
 }
 ctx.restore()
}
function showRooms(){
 const active=mode==='rooms';
 if(active&&$('transport').previousElementSibling===$('graph'))$('roomPanel').after($('graph'));
 if(!active&&$('transport').previousElementSibling!==$('graph'))$('transport').before($('graph'));
 $('playback').hidden=!active||!rooms;
 $('play').disabled=points.length<2;
 $('roomTools').hidden=!active;
 $('roomPanel').hidden=$('roomOptions').hidden=!active||!rooms;
 $('plot').hidden=active&&!rooms;
 if(!active)return;
 if(!rooms){loadRooms();return}
 const phaseName=phase?'제어 후':'제어 전';
 $('phase').querySelectorAll('button').forEach(b=>b.classList.toggle('active',+b.dataset.phase===phase));
 const field=$('roomTime');
 field.min=stampOf(0);field.max=stampOf(points.length-1);field.step=selected.interval||300;field.value=stampOf(cursor);
 charts.rooms=picks.map((name,j)=>{
  const k=rooms.names.indexOf(name);
  return [name+' · '+fmt(roomValue(cursor,k),2),'°C',palette[j],(_,i)=>roomValue(i,k),name]
 });
 let low=Infinity,high=-Infinity,cold='',hot='';
 Array.from($('roomGrid').children).forEach((button,k)=>{
  const v=roomValue(cursor,k),name=rooms.names[k],index=picks.indexOf(name);
  if(v!=null&&v<low){low=v;cold=name}
  if(v!=null&&v>high){high=v;hot=name}
  const color=roomColor(v);
  button.style.background=color;
  paintRoom(k,v,color,index);
  button.style.setProperty('--color',palette[index]||'transparent');
  button.setAttribute('aria-pressed',String(index>=0));
  button.lastElementChild.textContent=fmt(v,2);
  button.title=name+' · 제어 전 '+fmt(roomValue(cursor,k,0),2)+' °C → 제어 후 '+fmt(roomValue(cursor,k,1),2)+' °C · 쾌적 '+formatBand(comfortAt(cursor,name))
 });
 showComfort();
 if(inspected>=0)showInspection(inspected);
 $('roomTitle').textContent=rooms.names.length+'개 방 · '+phaseName;
 $('roomExtremes').textContent=cold?'최저 '+cold+' '+fmt(low,2)+' °C   /   최고 '+hot+' '+fmt(high,2)+' °C':''
}
function setMode(value){
 mode=value;
 if(points.length)chooseStep(cursor)
}
function toggleRoom(e){
 const button=e.target.closest('[data-room]');if(!button||!rooms)return;
 const name=rooms.names[+button.dataset.room],index=picks.indexOf(name);
 if(index>=0){if(picks.length>1)picks.splice(index,1)}
 else if(picks.length===4){$('roomStatus').textContent='비교 중인 방을 하나 제외한 뒤 추가하세요.';return}
 else picks.push(name);
 $('roomStatus').textContent='';showRooms();updateWindow()
}
$('roomGrid').onclick=$('floorMaps').onclick=toggleRoom;
$('phase').onclick=e=>{if(e.target.dataset.phase!=null){phase=+e.target.dataset.phase;chooseStep(cursor)}};
$('roomTime').onchange=e=>{
 const value=e.target.value;
 const i=points.findIndex((_,j)=>stampOf(j)===value);
 if(i<0){$('roomStatus').textContent='저장된 시각을 선택하세요. 간격은 '+(selected.interval||300)/60+'분입니다.';return}
 $('roomStatus').textContent='';chooseStep(i)
};
$('roomCSV').onclick=()=>{
 const header=['step','timestamp_before','timestamp_after',...rooms.names.flatMap(name=>[name+'_before_C',name+'_after_C'])];
 const lines=[header.map(v=>'"'+v.replaceAll('"','""')+'"').join(',')];
 for(const [i,p] of points.entries()){
  const row=[i,p[0],p[10]];
  for(let k=0;k<rooms.names.length;k++){
   row.push(roomValue(i,k,0)?.toFixed(2),roomValue(i,k,1)?.toFixed(2))
  }
  lines.push(row.join(','))
 }
 saveCSV(lines.join('\r\n'),group.building+'_'+selected.name+'_'+group.policy+'_rooms.csv')
};
const openRooms=()=>{setMode('rooms');$('time').scrollIntoView({block:'start'})};
$('roomLink').onclick=openRooms;
window.addEventListener('hashchange',()=>{if(location.hash==='#rooms')openRooms()});
const shortTime=i=>time(i).slice(5);
const L=67,R=18,T=12,B=34;
// Horizontal zoom follows the selected step. Vertical limits are local to each metric.
const yLimits=new Map();
let customWindow=null,drag=null,displayedMetric='';
function syncLimits(){
 displayedMetric=mode;
 const bounds=yLimits.get(mode),unit=charts[mode][0]?.[1]||(mode==='rooms'?'°C':'');
 $('yLabel').textContent='세로축'+(unit?' ('+unit+')':'');
 $('yMin').value=bounds?.[0]??'';
 $('yMax').value=bounds?.[1]??'';
 $('autoY').setAttribute('aria-pressed',String(!bounds));
 $('axisError').hidden=true
}
$('yForm').onsubmit=e=>{
 e.preventDefault();
 const lo=$('yMin').valueAsNumber,hi=$('yMax').valueAsNumber;
 if(!(hi>lo)||!Number.isFinite(hi-lo)){
  $('axisError').textContent='최솟값과 최댓값을 숫자로 입력하세요. 최댓값은 최솟값보다 커야 합니다.';
  $('axisError').hidden=false;
  return
 }
 yLimits.set(mode,[lo,hi]);syncLimits();draw()
};
$('autoY').onclick=()=>{yLimits.delete(mode);syncLimits();draw()};
$('resetAxes').onclick=()=>{
 yLimits.delete(mode);syncLimits();
 $('range').value='0';customWindow=null;hover=-1;updateWindow()
};
function windowLength(){
 if(customWindow)return customWindow.size;
 const range=$('range').value;
 const seconds=range==='hour'?3600:86400*Number(range);
 return seconds?Math.max(2,Math.round(seconds/(selected.interval||300))):points.length
}
function zoomTo(first,size){
 size=Math.min(points.length,Math.max(2,size));
 const left=Math.min(points.length-size,Math.max(0,first));
 customWindow=size<points.length?{left,size}:null;
 $('range').value=customWindow?'custom':'0';
 hover=-1;
 if(cursor<left||cursor>=left+size)chooseStep(left);
 else updateWindow()
}
function zoomBy(factor){
 const span=factor>1?windowLength():end-start;
 const size=Math.max(2,Math.round(span*factor));
 zoomTo(cursor-Math.floor(size/2),size)
}
$('zoomIn').onclick=()=>zoomBy(.5);
$('zoomOut').onclick=()=>zoomBy(2);
function cancelDrag(){
 drag=null;$('selection').hidden=true
}
canvas.onpointerdown=e=>{
 if(!points.length||!e.isPrimary||e.button!==0)return;
 stopPlay();hover=-1;draw();
 drag={id:e.pointerId,x:e.clientX,index:indexAt(e)};
 canvas.setPointerCapture(e.pointerId)
};
canvas.onpointermove=e=>{
 if(!points.length)return;
 if(!drag){hover=indexAt(e);draw();return}
 if(e.pointerId!==drag.id)return;
 const box=canvas.getBoundingClientRect(),selection=$('selection');
 const px=x=>Math.max(L,Math.min(box.width-R,x-box.left));
 const a=px(drag.x),b=px(e.clientX);
 selection.hidden=Math.abs(a-b)<5;
 selection.style.left=Math.min(a,b)+'px';
 selection.style.width=Math.abs(a-b)+'px'
};
canvas.onpointerup=e=>{
 if(!drag||e.pointerId!==drag.id)return;
 const a=drag.index,b=indexAt(e),moved=Math.abs(drag.x-e.clientX)>=5;
 cancelDrag();
 if(moved&&a!==b)zoomTo(Math.min(a,b),Math.abs(a-b)+1);
 else chooseStep(b)
};
canvas.onpointercancel=canvas.onlostpointercapture=cancelDrag;
canvas.onpointerleave=()=>{if(!drag){hover=-1;draw()}};
document.addEventListener('keydown',e=>{if(e.key==='Escape')cancelDrag()});
function updateWindow(){
 if(!points.length)return;
 if(displayedMetric!==mode)syncLimits();
 const n=windowLength();
 if(customWindow){
  if(cursor<customWindow.left||cursor>=customWindow.left+n){
   const offset=Math.floor((cursor-customWindow.left)/n);
   customWindow.left=Math.max(0,Math.min(points.length-n,customWindow.left+offset*n))
  }
  start=customWindow.left
 }else start=Math.floor(cursor/n)*n;
 end=Math.min(start+n,points.length);
 $('customRange').textContent='선택 '+(end-start)+'스텝';
 $('zoomIn').disabled=end-start<=2;
 $('zoomOut').disabled=end-start>=points.length;
 $('dates').textContent=shortTime(start)+' – '+shortTime(end-1);
 $('previous').disabled=start===0;$('next').disabled=end>=points.length;
 $('legend').innerHTML=charts[mode].map(([label,unit,color])=>`<span>${dot(color)}${esc(label)} ${unit?'('+unit+')':''}</span>`).join('');
 if(mode==='rooms'&&rooms?.comfort){
  const individual=rooms.comfort[cursor+phase]&&!Array.isArray(rooms.comfort[cursor+phase]);
  $('legend').insertAdjacentHTML('beforeend','<span><i class="bandKey"></i>쾌적 범위'+(individual?' ('+esc(picks[0])+')':'')+'</span>')
 }
 $('measure').querySelectorAll('button').forEach(b=>b.classList.toggle('active',b.dataset.v===mode));
 draw();
}
function draw(){
 if(!points.length)return;
 const w=canvas.clientWidth,h=canvas.clientHeight,pixel=window.devicePixelRatio||1;
 if(w<=L+R||!h)return;
 canvas.width=w*pixel;canvas.height=h*pixel;
 ctx.scale(pixel,pixel);
 const lines=charts[mode],count=end-start;
 let min=Infinity,max=-Infinity;
 for(const [,,,fn] of lines)for(let i=start;i<end;i++){const v=fn(points[i],i);if(Number.isFinite(v)){min=Math.min(min,v);max=Math.max(max,v)}}
 const hasBand=mode==='rooms'&&rooms?.comfort;
 if(hasBand)for(let i=start;i<end;i++){
  const pair=comfortAt(i,picks[0]);
  if(pair){min=Math.min(min,pair[0]);max=Math.max(max,pair[1])}
 }
 if(!Number.isFinite(min)){min=0;max=1}
 if(mode!=='temp'&&mode!=='rooms'){min=Math.min(min,0);max=Math.max(max,0)}
 const pad=(max-min||1)*.08;
 if(min!==0)min-=pad;
 max+=pad;
 const bounds=yLimits.get(mode);
 if(bounds){[min,max]=bounds}
 else{
  $('yMin').placeholder=String(+min.toPrecision(5));
  $('yMax').placeholder=String(+max.toPrecision(5))
 }
 let decimals=Math.min(12,Math.max(mode==='reward'?4:1,Math.ceil(-Math.log10((max-min)/4))+1));
 if(bounds){
  // Keep all five manual ticks exact, e.g. 20, 21.25, 22.5, 23.75, 25.
  const step=(max-min)/4;
  while(decimals<12&&[min,step].some(v=>Math.abs(v-Number(v.toFixed(decimals)))>step*1e-10))decimals++;
 }
 const x=i=>count===1?(L+w-R)/2:L+(i-start)*(w-L-R)/(count-1);
 const y=v=>T+(max-v)*(h-B-T)/(max-min);
 function clipPlot(){
  ctx.save();ctx.beginPath();ctx.rect(L,T,w-L-R,h-T-B);ctx.clip()
 }
 if(hasBand){clipPlot();drawComfortBand(x,y,w-R);ctx.restore()}
 ctx.font='12px "Segoe UI",sans-serif';ctx.fillStyle='#647888';ctx.textAlign='right';ctx.lineWidth=1;
 for(let i=0;i<=4;i++){
  const v=min+(max-min)*i/4,yy=y(v);
  ctx.fillText(fmt(v,decimals),L-11,yy+4,L-13);
  ctx.strokeStyle='#e6ebef';ctx.beginPath();ctx.moveTo(L,yy);ctx.lineTo(w-R,yy);ctx.stroke()
 }
 const ticks=Math.min(count,Math.max(2,Math.floor((w-L-R)/116)));
 for(let i=0;i<ticks;i++){
  const j=start+Math.round(i*(count-1)/(ticks-1||1));
  ctx.textAlign=i===0?'left':i===ticks-1?'right':'center';ctx.fillText(shortTime(j),x(j),h-9);
 }
 clipPlot();
 for(const [,,color,fn] of lines){
  ctx.strokeStyle=color;ctx.lineWidth=count>2000?1.2:1.9;ctx.lineJoin='round';ctx.beginPath();
  let first=true;
  for(let i=start;i<end;i++){const v=fn(points[i],i);if(!Number.isFinite(v)){first=true;continue}
   if(first)ctx.moveTo(x(i),y(v));else ctx.lineTo(x(i),y(v));first=false}
  ctx.stroke();
 }
 const j=hover>=start&&hover<end?hover:cursor;
 ctx.beginPath();ctx.moveTo(x(j),T);ctx.lineTo(x(j),h-B);ctx.lineWidth=1;ctx.strokeStyle='#5a7384';ctx.setLineDash([4,4]);ctx.stroke();ctx.setLineDash([]);
 for(const [,,color,fn] of lines){
  if(!Number.isFinite(fn(points[j],j)))continue;
  ctx.beginPath();ctx.fillStyle=color;ctx.arc(x(j),y(fn(points[j],j)),4,0,2*Math.PI);ctx.fill();ctx.lineWidth=1.6;ctx.strokeStyle='white';ctx.stroke()
 }
 ctx.restore();
 $('tip').hidden=hover<0;
 if(hover>=0){
  $('tip').innerHTML=`<b>${esc(shortTime(j))} · #${j}</b><br>`+lines.map(([label,u,c,fn,plain])=>dot(c)+esc(plain||label)+' '+fmt(fn(points[j],j),mode==='reward'?6:2)+' '+u).join('<br>');
  if(hasBand)$('tip').innerHTML+='<br>쾌적 범위 '+formatBand(comfortAt(j,picks[0]));
  $('tip').style.left=Math.max(0,Math.min(w-$('tip').offsetWidth,x(j)>w*.62?x(j)-$('tip').offsetWidth-12:x(j)+12))+'px';
 }
}
function indexAt(ev){const box=canvas.getBoundingClientRect();return Math.max(start,Math.min(end-1,start+Math.round((ev.clientX-box.left-L)/(box.width-L-R)*(end-start-1))))}
function chooseStep(i,playing=false){
 if(!playing)stopPlay();
 if(!points.length)return;
 cursor=Math.min(points.length-1,Math.max(0,Math.trunc(Number(i)||0)));hover=-1;
 $('slider').value=$('step').value=cursor;
 $('stamp').textContent=time(cursor);
 $('back').disabled=cursor===0;$('forward').disabled=cursor===points.length-1;
 const p=points[cursor];
 const data=[['운전 모드',modes[p[9]]||p[9]||'—'],['실내 온도 전 → 후',fmt(celsius(p[1]),2)+' → '+fmt(celsius(p[2]),2)+' °C'],['외기 온도',fmt(celsius(p[3]),2)+' °C'],['소비 에너지',fmt(p[4]+p[5],3)+' kWh'],['재실 인원',fmt(p[7],1)+' 명'],['보상',fmt(p[6],6)]];
 $('readout').innerHTML=data.map(([label,v])=>`<div><small>${label}</small><b>${esc(v)}</b></div>`).join('');
 showRooms();updateWindow();if(!playing)requestDetails()
}
function requestDetails(){
 const id=++detailID;clearTimeout(detailTimer);detail=null;
 if(snapshot||$('panel').hidden||!points.length||playTimer!==null)return;
 $('record').textContent='상세 기록을 불러오는 중…';
 detailTimer=setTimeout(async()=>{
  try{const answer=await api('/api/step?'+params());if(id!==detailID)return;detail=answer;renderDetail()}
  catch(e){if(id===detailID)$('record').textContent=e.message}
 },130)
}
function renderDetail(){
 if(!detail)return;
 const key=$('table').value,r=detail[key],a=r[0]||{};
 const spec={
  zones:[['구역','제어 전 °C','제어 후 °C','변화 °C','난방 기준 °C','냉방 기준 °C','재실 인원','풍량 m³/s','재실 이탈 분'],['zone','temp_before_k','temp_after_k','delta_temp_k','heating_setpoint_k','cooling_setpoint_k','occupancy','airflow_m3_s','occupied_violation_minutes']],
  ahus:[['공조기','운전 전','운전 후','급기 설정 °C','압력 Pa','재순환 비율','풍량 m³/s'],['ahu','run_before','run_after','supply_setpoint_k_after','pressure_setpoint_pa_after','recirculation_after','flow_m3_s_after']],
  vavs:[['VAV','공조기','구역','댐퍼 전','댐퍼 후','재열 밸브 전','재열 밸브 후','풍량 m³/s'],['vav','ahu','zones','damper_before','damper_after','reheat_valve_before','reheat_valve_after','flow_m3_s_after']]
 };
 let headings,records;
 if(spec[key]){
  const [h,fields]=spec[key];headings=h;
  records=r.map(row=>fields.map((k,i)=>{const v=row[k];return h[i].includes('°C')&&k!=='delta_temp_k'?fmt(celsius(v),3):typeof v==='number'?fmt(v,k.includes('flow')?6:3):v}))
 }else{
  const keys=Object.keys(a).filter(k=>!['timestamp','step','obs_id'].includes(k));
  if(key==='observations'){headings=['관측 항목','제어 전','제어 후'];records=keys.map(k=>[k,a[k],r[1]?.[k]])}
  else if(key==='actions'){headings=['행동 항목','정책 출력','실제 장치 명령'];records=keys.map(k=>[k,a[k],detail.native_actions[0]?.[k]])}
  else{headings=['항목','값'];records=keys.map(k=>[k,a[k]])}
 }
 const q=$('search').value.trim().toLowerCase();records=records.filter(row=>row.join(' ').toLowerCase().includes(q));
 $('record').innerHTML=records.length?'<table><thead><tr>'+headings.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+records.map(row=>'<tr>'+row.map(v=>'<td>'+esc(v??'—')+'</td>').join('')+'</tr>').join('')+'</tbody></table>':'해당 기록이 없습니다.';
 $('record').scrollTop=0
}


async function loadTimeline(keep=false){
 stopPlay();
 cancelDrag();
 if(!keep&&customWindow){customWindow=null;$('range').value='0'}
 const id=++loadID,prev=cursor;
 if(id===1&&location.hash==='#rooms')mode='rooms';
 points=[];rooms=null;roomLoading=false;charts.rooms=[];hover=-1;detailID++;clearTimeout(detailTimer);
 $('timeline').hidden=true;$('details').hidden=!!snapshot;$('tip').hidden=true;
 if(!selected.available){$('chartStatus').textContent='이 시나리오에는 저장된 스텝별 전환 기록이 없습니다.';return}
 $('chartStatus').textContent='시계열을 불러오는 중…';
 try{
  const data=snapshot?await unpack(selected.packed):await api('/api/series?'+params());
  if(id!==loadID)return;
  if(!data.length)throw Error('저장된 스텝이 없습니다.');
  points=data;$('chartStatus').textContent='';$('timeline').hidden=false;
  $('step').max=$('slider').max=data.length-1;
  chooseStep(keep?prev:Math.max(0,data.findIndex(p=>p[9]==='work')));
  if(id===1&&location.hash==='#rooms')$('time').scrollIntoView({block:'start'})
 }catch(e){if(id===loadID)$('chartStatus').textContent='시계열 표시 오류 · '+e.message}
}
function selectCase(c,keep=false){
 selected=c;matrix();focus();results();loadTimeline(keep)
}
function selectGroup(index,keep=false){
 const next=catalog.groups[index],old=selected;
 group=next;groupIndex=index;
 const chosen=keep&&old?group.cases.find(c=>c.name===old.name):null;
 const city=keep?$('city').value:'';
 $('city').innerHTML='<option value="">모든 기후</option>'+[...new Set(group.cases.map(c=>c.city))].sort().map(c=>`<option value="${esc(c)}">${esc(cities[c]||c)}</option>`).join('');
 $('city').value=city;if(!keep){$('state').value='';$('panel').hidden=true;$('open').textContent='관측 · 행동 · 설비 보기'}
 stats();
 const current=chosen||group.cases.find(c=>c.done&&c.available)||group.cases.find(c=>c.available)||group.cases[0];
 if(chosen&&chosen.saved===old.saved&&chosen.available===old.available&&points.length){selected=current;matrix();focus();results()}
 else selectCase(current,!!chosen)
}
async function refresh(){
 if(loading)return;loading=true;$('refresh').disabled=true;
 try{
  const data=snapshot||await api('/api/catalog');
  if(!data.groups.length){$('content').hidden=true;throw Error('실험 결과가 없습니다. 평가를 먼저 실행해 주세요.')}
  error('');catalog=data;
  $('content').hidden=false;
  $('updated').textContent=(snapshot?'저장본 ':'갱신 ')+catalog.updated.slice(5,16);
  $('run').innerHTML=data.groups.map((g,i)=>`<option value="${i}">${esc(g.building)} · ${esc(g.policy)} · ${esc(g.run.startsWith('batch_'+g.building+'_'+g.policy)?'배치'+g.run.slice(('batch_'+g.building+'_'+g.policy).length):g.run)}</option>`).join('');
  const idx=group?data.groups.findIndex(g=>groupKey(g)===groupKey(group)):-1;
  $('run').value=String(Math.max(0,idx));selectGroup(Math.max(0,idx),idx>=0)
 }catch(e){error(e.message)}
 finally{loading=false;$('refresh').disabled=false}
}
$('run').onchange=e=>selectGroup(+e.target.value);
$('metric').onchange=matrix;
$('city').onchange=$('state').onchange=results;
$('refresh').hidden=!!snapshot;$('refresh').onclick=refresh;
$('download').onclick=download;
$('matrix').onclick=$('results').onclick=e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.sort){ascending=sortKey===b.dataset.sort?!ascending:true;sortKey=b.dataset.sort;results();return}
 if(b.dataset.case!=null){selectCase(group.cases[+b.dataset.case]);if(e.currentTarget.id==='results'||innerWidth<=920)$('focus').scrollIntoView({block:'start'})}
};
$('measure').onclick=e=>{if(e.target.dataset.v){setMode(e.target.dataset.v);
 if(mode!=='rooms'&&location.hash==='#rooms')history.replaceState(null,'','#time')}};
$('range').onchange=()=>{customWindow=null;hover=-1;updateWindow()};
$('previous').onclick=()=>chooseStep(start-windowLength());$('next').onclick=()=>chooseStep(end);
$('slider').oninput=e=>chooseStep(e.target.value);$('step').onchange=e=>chooseStep(e.target.value);
$('back').onclick=()=>chooseStep(cursor-1);$('forward').onclick=()=>chooseStep(cursor+1);
$('open').onclick=()=>{$('panel').hidden=!$('panel').hidden;$('open').textContent=$('panel').hidden?'관측 · 행동 · 설비 보기':'상세 기록 닫기';requestDetails()};
$('table').onchange=()=>{$('search').value='';renderDetail()};$('search').oninput=renderDetail;
$('footer').textContent=(snapshot?'저장본 · 최신 결과와 센서·설비별 상세 값은 프로젝트의 dashboard.cmd에서 확인할 수 있습니다.':'로컬 실험 결과 · 60초마다 갱신합니다. 그래프를 클릭해 해당 스텝의 상세 기록을 확인하세요.')+' 재실 온도 이탈은 사람이 있는 구역의 온도 기준 이탈 시간을 합산합니다.';
window.addEventListener('resize',draw);
if(!snapshot)setInterval(()=>{if(!document.hidden&&playTimer===null)refresh()},60000);
refresh();
