"use strict";
// Same conventions as backtest/metrics_contract.py. Rebase independently at
// the first observed close in the selected window, including for drawdowns.
function metrics(run, dates, start, end) {
  if (end <= start || start < 0 || end >= dates.length) throw Error("Choose at least two trading closes.");
  const days=(Date.parse(dates[end])-Date.parse(dates[start]))/86400000;
  const count=end-start, values=run.nav, initial=values[start], total=100*(values[end]/initial-1);
  let high=initial,dd=0,mean=0,m2=0,trough=start;
  const growth=[],loss=[];
  for(let i=start;i<=end;i++){
    const n=values[i];
    high=Math.max(high,n);
    const draw=100*(n/high-1);
    if (draw<dd){dd=draw;trough=i;}
    growth.push(100*n/initial);
    loss.push(draw);
    if(i===start)continue;
    const r=n/values[i-1]-1;
    const delta=r-mean;
    mean+=delta/(i-start);
    m2+=delta*(r-mean);
  }
  const std=count>1 ? Math.sqrt(Math.max(0,m2/(count-1))) : null;
  const cagr=days>=365 ? 100*((values[end]/initial)**(365.25/days)-1) : null;
  return {run,total,cagr,dd,trough,growth,loss,sharpe:std ? Math.sqrt(252)*mean/std : null,
          vol:std===null ? null : 100*std*Math.sqrt(252)};
}
function calendar(group, dates, start, end) {
  const base=group.run.nav;
  const years=new Map();
  let anchor=base[start];
  for(let i=start+1;i<=end;i++) {
    const key=dates[i].slice(0,4);
    if(!years.has(key)) anchor=base[i-1];
    years.set(key,100*(base[i]/anchor-1));
  }
  return years;
}
