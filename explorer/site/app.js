"use strict";
const $=id=>document.getElementById(id);
const create=(tag,content)=>{const node=document.createElement(tag);node.textContent=content;return node;};
const {dates,runs}=HISTORY;
const fmtDate=new Intl.DateTimeFormat("en-GB",{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
const when=i=>fmtDate.format(new Date(dates[i]));
const num=(value,dp=2)=>value==null?"—":value.toLocaleString("en-IN",{minimumFractionDigits:dp,maximumFractionDigits:dp});
const percent=value=>value==null?"—":num(value)+"%";
const rupee=value=>"₹"+num(value);
const source="https://github.com/manan0308/momentum-strats/tree/03656134bade0c58470e505bee80d9d55634a227/backtest/outputs/";
const colors=["#116856","#a84a1e"], letters=["A","B"];
const name=r=>r.name+" · Top "+num(r.size,0)+(r.kind==="diagnostic"?" ⚠":"");
const tag=r=>({matrix:"G15",repair:"G15 SMA150",allocation:"G16 allocation",diagnostic:"Noncausal"})[r.kind];
let first=0,last=dates.length-1,selection=[2,5],items=[],ranked=[],mode="growth",cursor=null;
for(const id of ["start","end"]) {
  $(id).min=dates[0];$(id).max=dates.at(-1);
}
function updateDates(preset) {
  $("start").value=dates[first];$("end").value=dates[last];
  document.querySelectorAll("[data-years]").forEach(b=>b.setAttribute("aria-pressed",String(+b.dataset.years===preset)));
  $("error").hidden=true;
  $("window").textContent=when(first)+" – "+when(last)+" · "+num(last-first+1,0)+" sessions";
  refresh();
}
function customDates(){
  const lo=$("start").value,hi=$("end").value;
  const i=dates.findIndex(d=>d>=lo),j=dates.findLastIndex(d=>d<=hi);
  if(!lo||!hi||lo<dates[0]||hi>dates.at(-1)||i<0||j<=i){
    $("error").textContent="Choose at least two trading sessions within the archive. The results below still show the previous dates.";
    $("error").hidden=false;return;
  }
  first=i;last=j;updateDates(null);
}
$("start").onchange=customDates;$("end").onchange=customDates;
document.querySelectorAll("[data-years]").forEach(b=>b.onclick=()=>{
  const n=+b.dataset.years;
  const target=new Date(dates.at(-1));target.setUTCFullYear(target.getUTCFullYear()-n);
  first=n?dates.findLastIndex(d=>d<=target.toISOString().slice(0,10)):0;
  last=dates.length-1;updateDates(n);
});
function refresh(){
  const size=+$("universe").value,diagnostic=$("diagnostic").checked;
  $("warning").hidden=!diagnostic;
  items=[];
  runs.forEach((run,id)=>{
    if((!size||run.size===size)&&(diagnostic||run.kind!=="diagnostic")){
      items.push({...metrics(run,dates,first,last),id});
    }
  });
  for(const [pos,letter] of letters.entries()){
    const box=$(letter);box.replaceChildren();
    for(const item of items)box.add(new Option(name(item.run),item.id));
    const prior=runs[selection[pos]],match=items.find(x=>x.id===selection[pos])||
      items.find(x=>x.run.name===prior.name)||items.find(x=>x.id!==selection[1-pos]);
    selection[pos]=match.id;
  }
  if(selection[0]===selection[1])selection[1]=items.find(x=>x.id!==selection[0]).id;
  if(items[0].cagr===null && $("order").value==="cagr")$("order").value="total";
  $("order").querySelector('[value="cagr"]').disabled=items[0].cagr===null;
  compare();
}
function pick(pos,id,scroll=false){
  if(selection[1-pos]===id)selection[1-pos]=selection[pos];
  selection[pos]=id;compare();
  if(scroll){
    $(letters[pos]).focus({preventScroll:true});
    document.querySelector(".pair").scrollIntoView({block:"start"});
  }
}
for(const id of ["universe","diagnostic"])$(id).onchange=refresh;
letters.forEach((id,pos)=>$(id).onchange=()=>pick(pos,+$(id).value));
const pair=()=>selection.map(id=>items.find(x=>x.id===id));
function compare(){
  pair().forEach((r,i)=>{
    const id=letters[i];$(id).value=r.id;
    $("name"+id).textContent=name(r.run);
    const metrics=$("stats"+id);metrics.replaceChildren();
    const tiles=[["Final ₹",num(r.growth.at(-1))],
      r.cagr===null?["Return",percent(r.total)]:["CAGR",percent(r.cagr)],
      ["Sharpe",num(r.sharpe)],["Max fall",percent(r.dd)]];
    for(const [label,value] of tiles){
      const tile=document.createElement("div");tile.append(create("dt",label),create("dd",value));metrics.append(tile);
    }
    $("rule"+id).textContent=id+" · "+name(r.run)+". "+r.run.description+" Deepest drawdown on "+when(r.trough)+".";
  });
  renderYears();renderRanking();cursor=null;draw();
}
function renderYears() {
  const table=$("years"),annual=pair().map(group=>calendar(group,dates,first,last));
  const body=table.tBodies[0];body.replaceChildren();
  for(const year of annual[0].keys()){
    const row=body.insertRow();
    row.insertCell().textContent=year;
    for(const series of annual){
      const change=series.get(year);
      const td=row.insertCell();
      td.textContent=percent(change);
      td.style.color=change>=0?colors[0]:colors[1];
    }
  }
}
function renderRanking(){
  const by=$("order").value;
  const table=$("ranking").tBodies[0];table.replaceChildren();
  const studies=items.filter(r=>r.run.kind==="diagnostic");
  const main=items.filter(r=>r.run.kind!=="diagnostic");
  main.sort((a,b)=>(by==="vol"?a[by]-b[by]:b[by]-a[by]));
  ranked=[...main,...studies];
  $("rankNote").textContent=main.length+" ranked runs"+(studies.length?" and "+studies.length+" separate diagnostics":"")+" · "+when(first)+" – "+when(last);
  for(const r of ranked){
    if(r===studies[0]){
      const row=table.insertRow();row.className="diagnostic";
      const cell=row.insertCell();cell.colSpan=8;cell.textContent="Excluded from ranking · hindsight sector labels";
    }
    const tr=table.insertRow(),active=selection.indexOf(r.id);
    if(active>=0)tr.className="chosen "+letters[active].toLowerCase();
    const link=create("a",r.run.name);link.href=source+r.run.directory;
    link.setAttribute("aria-label",name(r.run)+" source run");
    tr.insertCell().append(link);tr.insertCell().textContent="Top "+num(r.run.size,0);
    for(const [label,key] of [["Return","total"],["CAGR","cagr"],["Sharpe","sharpe"],["Max fall","dd"],["Vol.","vol"]]){
      const cell=tr.insertCell(),text=key==="sharpe"?num(r[key]):percent(r[key]);
      const title=create("span",label);title.className="metric-label";
      cell.append(title,text);
    }
    const actions=tr.insertCell();
    letters.forEach((letter,i)=>{
      const btn=create("button",letter);btn.className=letter.toLowerCase();
      btn.setAttribute("aria-label","Set "+letter+" to "+name(r.run));
      btn.setAttribute("aria-pressed",String(active===i));
      btn.onclick=()=>pick(i,r.id,true);actions.append(btn);
    });
  }
}
$("order").onchange=renderRanking;
function csv(filename,rows){
  const body=rows.map(row=>row.map(value=>'"'+String(value??"").replaceAll('"','""')+'"').join(",")).join("\r\n");
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([body],{type:"text/csv;charset=utf-8"}));
  a.download=filename+"-"+dates[first]+"-"+dates[last]+".csv";a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
$("downloadRanks").onclick=()=>csv("historical-results",[
  ["start","end","strategy","universe","study","return_pct","cagr_pct","sharpe","max_drawdown_pct","annual_vol_pct","source"],
  ...ranked.map(r=>[dates[first],dates[last],r.run.name,r.run.size,tag(r.run),r.total,r.cagr,r.sharpe,r.dd,r.vol,source+r.run.directory])
]);
$("downloadPair").onclick=()=>{
  const [a,b]=pair(),head=["date"];
  for(const item of [a,b]) for(const title of ["growth_of_100","drawdown_pct"])head.push(name(item.run)+" · "+tag(item.run)+" · "+title);
  csv("daily-comparison",[head,...dates.slice(first,last+1).map((d,i)=>[d,a.growth[i],a.loss[i],b.growth[i],b.loss[i]])]);
};
const canvas=$("graph"),tip=$("tip");
const left=62,right=12;
function draw(){
  const w=canvas.clientWidth,h=canvas.clientHeight,pixel=window.devicePixelRatio||1;
  canvas.width=w*pixel;canvas.height=h*pixel;
  const c=canvas.getContext("2d");c.scale(pixel,pixel);
  const isLoss=mode==="loss",isLog=mode==="log",width=w-left-right,height=h-50;
  const series=pair().map(group=>isLoss?group.loss:group.growth);
  const vals=series.flat(),m=last-first;
  const transform=v=>isLog?Math.log(v):v;
  const lo=transform(Math.min(...vals)),hi=transform(Math.max(...vals)),span=hi-lo||1;
  const x=i=>left+width*i/m,y=value=>18+height*(1-(transform(value)-lo)/span);
  $("graphTitle").textContent=isLoss?"Drawdown from peak":"Growth of ₹100";
  $("chartNote").textContent=isLoss?"Each peak resets within the chosen dates.":isLog?"Equal chart distances represent equal percentage changes.":"Both portfolios start at ₹100 on the first selected close.";
  c.font="12px system-ui";c.textAlign="right";c.textBaseline="middle";
  const steps=hi===lo?1:5;
  for(let j=0;j<=steps;j++){
    const level=lo+(hi-lo)*j/steps, v=isLog?Math.exp(level):level, yy=y(v);
    c.fillStyle="#56696b";
    c.fillText(isLoss?num(v,1)+"%":"₹"+num(v,Math.abs(hi-lo)<10&&!isLog?1:0),left-9,yy);
    c.strokeStyle="#dbe2df";c.lineWidth=1;c.beginPath();c.moveTo(left,yy);c.lineTo(w-right,yy);c.stroke();
  }
  c.textBaseline="bottom";c.textAlign="center";
  // Endpoint labels extend inward. Reserve an extra label's width.
  const ticks=Math.min(m,Math.max(1,Math.floor(width/100)-1));
  for(let j=0;j<=ticks;j++){
    const i=Math.round(j*m/ticks);
    c.textAlign=j===0?"left":j===ticks?"right":"center";
    c.fillText(when(first+i),x(i),h-3);
  }
  series.forEach((s,j)=>{
    c.beginPath();c.strokeStyle=colors[j];c.lineWidth=1.8;c.lineJoin="round";
    s.forEach((n,i)=>{if(i)c.lineTo(x(i),y(n));else c.moveTo(x(i),y(n));});c.stroke();
  });
  canvas.setAttribute("aria-valuemax",String(m));
  canvas.setAttribute("aria-valuenow",String(cursor??m));
  const at=cursor??m;
  const readout=when(first+at)+" · "+series.map((s,j)=>letters[j]+" "+(isLoss?percent(s[at]):rupee(s[at]))).join(" · ");
  canvas.setAttribute("aria-valuetext",readout);
  tip.hidden=cursor===null;
  if(cursor!==null){
    const xx=x(cursor);
    c.beginPath();c.lineWidth=1;c.strokeStyle="#758689";c.moveTo(xx,12);c.lineTo(xx,h-30);c.stroke();
    let text=when(first+cursor);
    series.forEach((s,j)=>{
      const v=s[cursor];c.fillStyle=colors[j];c.beginPath();c.arc(xx,y(v),4,0,2*Math.PI);c.fill();
      text+="\n"+letters[j]+"   "+(isLoss?percent(v):rupee(v));
    });
    tip.textContent=text;
    tip.style.top="9px";tip.style.left=Math.max(1,Math.min(w-tip.offsetWidth,xx>w/2?xx-tip.offsetWidth-10:xx+10))+"px";
  }
}
canvas.onpointerdown=canvas.onpointermove=e=>{
  const width=canvas.clientWidth-left-right;
  cursor=Math.round((last-first)*Math.max(0,Math.min(1,(e.clientX-canvas.getBoundingClientRect().left-left)/width)));
  draw();
};
canvas.onpointerleave=e=>{
  if(e.pointerType==="mouse"&&document.activeElement!==canvas){cursor=null;draw();}
};
document.addEventListener("pointerdown",e=>{
  if(cursor!==null&&!e.target.closest("#graph,#step")){cursor=null;draw();}
});
function inspect(key){
  if(key==="Escape")cursor=null;
  else if(key==="Home")cursor=0;
  else if(key==="End")cursor=last-first;
  else {
    const previous=key==="ArrowLeft"||key==="ArrowDown";
    cursor=cursor===null?(previous?last-first:0):
      Math.max(0,Math.min(last-first,cursor+(previous?-1:1)));
  }
  draw();
}
canvas.onkeydown=e=>{
  if(!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Home","End","Escape"].includes(e.key))return;
  e.preventDefault();inspect(e.key);
};
for(const [id,key] of [["previous","ArrowLeft"],["next","ArrowRight"]]){
  $(id).onclick=()=>{
    inspect(key);
    $("readout").textContent=canvas.getAttribute("aria-valuetext");
  };
}
document.querySelectorAll("[data-mode]").forEach(b=>b.onclick=()=>{
  mode=b.dataset.mode;cursor=null;
  document.querySelectorAll("[data-mode]").forEach(k=>k.setAttribute("aria-pressed",String(k===b)));draw();
});
updateDates(0);
new ResizeObserver(draw).observe(canvas);
