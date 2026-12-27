/* Financials section of the stock page. Draws the files built by scripts/build_financials.py.
   index.html calls Fin.mount(element, symbol) on every render and Fin.put(symbol, data) after a live lookup. */
window.Fin=(()=>{
const DATA={},GOT={},MODE={},PICK={},HELP={};   // per symbol data; per chart Annual/Quarterly, selected period, open help
const STALE=6*3600e3;
let box=null,cur=null,width=0;
const REPO=(()=>{const m=location.hostname.match(/^([^.]+)\.github\.io$/),r=location.pathname.split('/')[1];return m&&r?m[1]+'/'+r:'boxoJoe/Lotbook'})();
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ok=v=>typeof v==='number'&&isFinite(v);
const SIGN={USD:'$',TWD:'NT$',EUR:'€',GBP:'£',JPY:'¥',CNY:'CN¥',CAD:'C$',AUD:'A$',HKD:'HK$',INR:'₹',KRW:'₩',BRL:'R$',CHF:'CHF ',ILS:'₪'};
const sign=c=>SIGN[c]??(c?c+' ':'');
const minus=(v,s)=>(v<0?'−':'')+s;
function short(v){const a=Math.abs(v),f=(d,u)=>{const x=a/d;return x.toFixed(x>=100||x===Math.round(x)?0:x>=10?1:2)+u};
  return minus(v,a>=1e12?f(1e12,'T'):a>=1e9?f(1e9,'B'):a>=1e6?f(1e6,'M'):a>=1e3?f(1e3,'K'):a?a.toFixed(a<10?2:0):'0')}
const money=(v,c)=>minus(v,sign(c)+short(Math.abs(v)));
const share=(v,c)=>minus(v,sign(c)+Math.abs(v).toFixed(Math.abs(v)<1&&Math.abs(v*100-Math.round(v*100))>1e-6?3:2));
const pct=(v,d=1)=>minus(v,Math.abs(v).toFixed(d)+'%');
const MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const monYr=e=>MON[+e.slice(5,7)-1]+' ’'+e.slice(2,4);
const day=e=>MON[+e.slice(5,7)-1]+' '+(+e.slice(8,10))+', '+e.slice(0,4);
const label=(e,q)=>!q&&e.slice(5,7)==='12'?e.slice(0,4):monYr(e);
const longLabel=(e,q)=>(q?'Quarter to ':'Year to ')+MON[+e.slice(5,7)-1]+' '+e.slice(0,4);
const link=(u,t)=>`<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${t}</a>`;
const yahoo=(s,p)=>'https://finance.yahoo.com/quote/'+encodeURIComponent(s)+'/'+p;

/* ---- drawing ---- */
function ticks(lo,hi,n=4){
  if(lo===hi)hi=lo+1;const raw=(hi-lo)/n,p=10**Math.floor(Math.log10(raw)),st=[1,2,2.5,5,10].map(k=>k*p).find(k=>k>=raw-1e-12);
  const a=Math.floor(lo/st+1e-9)*st,out=[];for(let v=a;v<hi+st*.999;v+=st)out.push(Math.abs(v)<st/1e6?0:v);return out;
}
const text=(x,y,s,o='')=>`<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" ${o}>${esc(s)}</text>`;
function bar(x,y0,y1,w,fill){ // rounded at the data end, square on the baseline
  const h=Math.abs(y1-y0),r=Math.min(3,w/2,h),up=y1<y0,s=up?1:-1;if(h<.5)return`<rect x="${x}" y="${Math.min(y0,y1)-.5}" width="${w}" height="1" style="fill:${fill}"/>`;
  return`<path d="M${x},${y0}V${y1+s*r}Q${x},${y1} ${x+r},${y1}H${x+w-r}Q${x+w},${y1} ${x+w},${y1+s*r}V${y0}Z" style="fill:${fill}"/>`;
}
/* Periods across; optional percent line in its own band above, so it never shares a scale with the bars */
function frame({W,H,labels,lo,hi,fmt,line,pick,body}){
  const axis=52,T=ticks(Math.min(0,lo),Math.max(0,hi)),band=line?50:8,bot=H-22,mn=T[0],mx=T.at(-1),n=labels.length,cw=(W-axis)/n;
  const Y=v=>band+(mx-v)/(mx-mn)*(bot-band),X=i=>cw*(i+.5);
  let g=pick!=null?`<rect class="fpick" x="${cw*pick}" y="0" width="${cw}" height="${bot}" rx="6"/>`:'';
  for(const v of T)g+=`<line class="${v===0?'fzero':'fgrid'}" x1="0" x2="${W-axis}" y1="${Y(v)}" y2="${Y(v)}"/>`+text(W,Y(v)+4,fmt(v),'text-anchor="end"');
  const every=cw<38?2:1;labels.forEach((l,i)=>{if((n-1-i)%every===0)g+=text(X(i),H-5,l,'text-anchor="middle"')});
  g+=body(X,Y,cw);
  if(line){
    const p=line.map((v,i)=>ok(v)?[i,v]:null).filter(Boolean),a=Math.min(...p.map(k=>k[1])),b=Math.max(...p.map(k=>k[1])),LY=v=>b===a?30:38-(v-a)/(b-a)*16;
    let d='',prev=-9;for(const[i,v]of p){d+=(i===prev+1?'L':'M')+X(i).toFixed(1)+','+LY(v).toFixed(1);prev=i}
    g+=`<path d="${d}" fill="none" stroke-width="2" style="stroke:var(--f2)"/>`;
    p.forEach(([i,v])=>{g+=`<circle cx="${X(i)}" cy="${LY(v)}" r="4" class="fdot" style="fill:var(--f2)"/>`+((n-1-i)%every===0?text(X(i),LY(v)-8,pct(v),'text-anchor="middle" class="fval"'):'')});
  }
  for(let i=0;i<n;i++)g+=`<rect data-i="${i}" x="${cw*i}" y="0" width="${cw}" height="${H}" fill="transparent"/>`;
  return g;
}
function groupBars(rows,keys,X,Y,cw){
  const w=Math.min(26,(cw*.78-2*(keys.length-1))/keys.length),tot=w*keys.length+2*(keys.length-1);
  return rows.map((r,i)=>keys.map(([k,c],j)=>ok(r[k])?bar(+(X(i)-tot/2+j*(w+2)).toFixed(1),Y(0),Y(r[k]),+w.toFixed(1),c):'').join('')).join('');
}
const range=(rows,keys)=>{const v=rows.flatMap(r=>keys.map(k=>r[k])).filter(ok);return[Math.min(0,...v),Math.max(0,...v)]};

/* ---- data for each chart: {rows, draw(W,pick), say(row)} or null when this stock has nothing to show ---- */
const margin=r=>ok(r.rev)&&r.rev>0&&ok(r.ni)?r.ni/r.rev*100:null;
function performance(f,q){
  const rows=(q?f.q:f.a||[])?.filter(r=>ok(r.rev)||ok(r.ni))||[];if(!rows.length)return null;
  const m=rows.map(margin).map(v=>v!=null&&Math.abs(v)<=300?v:null),[lo,hi]=range(rows,['rev','ni']);
  return{rows,draw:(W,pick)=>[210,frame({W,H:210,labels:rows.map(r=>label(r.e,q)),lo,hi,fmt:short,line:m.some(ok)?m:null,pick,body:(X,Y,cw)=>groupBars(rows,[['rev','var(--f1)'],['ni','var(--f3)']],X,Y,cw)})],
    say:r=>`${longLabel(r.e,q)}: revenue <b>${ok(r.rev)?money(r.rev,f.cur):'—'}</b>, net income <b>${ok(r.ni)?money(r.ni,f.cur):'—'}</b>${margin(r)!=null?`, net margin <b>${pct(margin(r))}</b>`:''}`};
}
function steps(r){
  const s=[['Revenue',r.rev,'t']];let at=r.rev;const go=(name,to,total)=>{s.push([name,to-at,'d',at]);at=to;s.push([total,to,'t'])};
  if(ok(r.gp)&&ok(r.oi))go('Cost of sales',r.gp,'Gross profit');
  if(ok(r.oi))go(ok(r.gp)?'Op. costs':'All op. costs',r.oi,'Op. income');
  if(ok(r.pre)){if(ok(r.oi)){s.push(['Other income',r.pre-at,'d',at]);at=r.pre}else go('Costs',r.pre,'Pretax profit')}
  s.push([ok(r.pre)?'Taxes & other':'Other & taxes',r.ni-at,'d',at],['Net income',r.ni,'t']);return s;
}
function conversion(f,q){
  const rows=(q?f.q:f.a||[])?.filter(r=>ok(r.rev)&&r.rev>0&&ok(r.ni)&&(ok(r.oi)||ok(r.pre)))||[];if(!rows.length)return null;
  return{rows,pager:true,draw:(W,pick)=>{
    const S=steps(rows[pick??rows.length-1]),H=230,n=S.length,cw=W/n,w=Math.min(46,cw-8),top=18,bot=H-32,ends=S.flatMap(s=>s[2]==='t'?[0,s[1]]:[s[3],s[3]+s[1]]),mn=Math.min(...ends),mx=Math.max(...ends),
      Y=v=>top+(mx-v)/((mx-mn)||1)*(bot-top-(mn<0?14:0));let g='',lev=null;
    S.forEach(([name,v,kind,from],i)=>{
      const x=cw*i+(cw-w)/2,a=kind==='t'?0:from,b=kind==='t'?v:from+v,up=Math.min(Y(a),Y(b)),h=Math.max(1.5,Math.abs(Y(a)-Y(b)));
      if(lev!=null)g+=`<line class="flink" x1="${x-(cw-w)}" x2="${x}" y1="${Y(lev)}" y2="${Y(lev)}"/>`;
      g+=`<rect x="${x.toFixed(1)}" y="${up.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="2" style="fill:${kind==='t'?'var(--f1)':v<0?'var(--dn)':'var(--up)'}"/>`;
      const below=kind==='t'&&v<0;g+=text(x+w/2,below?up+h+11:up-5,short(v),'text-anchor="middle" class="fval"');lev=b;
      name.split(/ (?=\S+$)/).forEach((t,k)=>{g+=text(x+w/2,H-16+k*11,t,'text-anchor="middle" class="fsm"')});
    });
    return[H,`<line class="fzero" x1="0" x2="${W}" y1="${Y(0)}" y2="${Y(0)}"/>`+g]},
    say:r=>`${longLabel(r.e,q)}: `+(r.ni<0?`the company lost <b>${money(-r.ni,f.cur)}</b> on ${money(r.rev,f.cur)} of revenue`:`the company kept <b>${pct(r.ni/r.rev*100)}</b> of ${money(r.rev,f.cur)} in revenue as profit`)};
}
function dots(rows,q,cur,fmtAxis,fmtVal){
  const v=rows.flatMap(r=>[r.act,r.est]).filter(ok),pad=Math.max(...v.map(Math.abs))*.06,lo=Math.min(0,...v),hi=Math.max(0,...v);
  return{rows,draw:(W,pick)=>[180,frame({W,H:180,labels:rows.map(r=>label(r.e,q)),lo:lo<0?lo-pad:0,hi:hi>0?hi+pad:0,fmt:fmtAxis,pick,body:(X,Y)=>rows.map((r,i)=>
      (ok(r.act)?`<circle cx="${X(i)}" cy="${Y(r.act)}" r="6.5" style="fill:${!ok(r.est)||r.act===r.est?'var(--f1)':r.act>r.est?'var(--up)':'var(--dn)'}"/>`:'')
      +(ok(r.est)?`<circle cx="${X(i)}" cy="${Y(r.est)}" r="6.5" class="fest"/>`:'')).join('')})],
    say:r=>{const n=longLabel(r.e,q);if(!ok(r.act))return`${n}: forecast <b>${fmtVal(r.est)}</b>`;
      if(!ok(r.est))return`${n}: actual <b>${fmtVal(r.act)}</b>`;const d=r.act-r.est,p=r.est?Math.abs(d/r.est*100):null;
      return`${n}: actual <b>${fmtVal(r.act)}</b>, forecast ${fmtVal(r.est)} (${Math.abs(d)<1e-9?'in line':`<span class="${d>0?'up':'dn'}">${d>0?'beat':'missed'}${p!=null&&p<1000?' by '+p.toFixed(1)+'%':''}</span>`})`}};
}
function revenueVs(f,q){
  const log=f.reLog||{},re=f.re||{};if(re.cur&&re.cur!==f.cur)return null;
  const rows=((q?f.q:f.a)||[]).filter(r=>ok(r.rev)).map(r=>({e:r.e,act:r.rev,est:log[(q?'q:':'y:')+r.e]})),last=rows.at(-1)?.e||'';
  const next=((q?re.q:re.y)||[]).filter(r=>r.e>last&&ok(r.est)).slice(0,q?1:2);
  if(!rows.length)return null;return dots([...rows.slice(q?-5:-4),...next],q,f.cur,short,v=>money(v,f.cur));
}
function epsVs(f,q){
  const E=f.eps||{},Q=(E.q||[]).filter(r=>ok(r.act)),c=E.cur||'USD';let rows;
  if(q){rows=Q.slice(-6).map(r=>({e:r.e,act:r.act,est:r.est}));
    // The forecast quarter follows the last reported one only when that report is the previous quarter
    const nx=E.next,l=rows.at(-1);if(nx&&ok(nx.est)&&l){const lim=new Date(nx.d+'T12:00Z');lim.setUTCDate(lim.getUTCDate()-5);const fm=+f.a.at(-1).e.slice(5,7);
      let y=lim.getUTCFullYear(),m=lim.getUTCMonth();if(!m){m=12;y--}while((m-fm)%3)if(!--m){m=12;y--}
      const e=new Date(Date.UTC(y,m,0)).toISOString().slice(0,10);if(e>l.e)rows.push({e,est:nx.est})}}
  else{ // analysts' basis differs from the audited statements, so years are the sum of their four quarters
    const fm=+f.a.at(-1).e.slice(5,7),by={};for(const r of Q){const y=+r.e.slice(0,4),m=+r.e.slice(5,7);(by[m>fm?y+1:y]??=[]).push(r)}
    rows=Object.entries(by).filter(([,v])=>v.length===4).map(([y,v])=>{const s=k=>v.every(r=>ok(r[k]))?+v.reduce((t,r)=>t+r[k],0).toFixed(2):undefined;
      return{e:new Date(Date.UTC(+y,fm,0)).toISOString().slice(0,10),act:s('act'),est:s('est')}}).slice(-4);
    const last=rows.at(-1)?.e||f.a.at(-1).e;rows.push(...(E.y||[]).filter(r=>r.e>last&&ok(r.est)).slice(0,2))}
  return rows.some(r=>ok(r.act))?dots(rows,q,c,v=>minus(v,Math.abs(v).toFixed(2)),v=>share(v,c)):null;
}
function dividends(f){
  const D=f.div;if(!D||!D.y?.length)return null;const now=String(new Date().getFullYear()),rows=D.y.slice(-6).map(r=>({...r,yld:r.px>0?r.dps/r.px*100:null})),[,hi]=range(rows,['dps']);
  return{rows,draw:(W,pick)=>[200,frame({W,H:200,labels:rows.map(r=>r.y+(String(r.y)===now?' so far':'')),lo:0,hi,fmt:v=>v.toFixed(2),line:rows.map(r=>r.yld),pick,body:(X,Y,cw)=>groupBars(rows,[['dps','var(--f3)']],X,Y,cw)})],
    say:r=>`${r.y}${String(r.y)===now?' so far':''}: <b>${share(r.dps,D.cur)}</b> per share, a yield of <b>${pct(r.yld,2)}</b> on the ${String(r.y)===now?'latest':'year-end'} price of ${share(r.px,D.cur)}`};
}
function debt(f,q){
  const rows=((q?f.q:f.a)||[]).filter(r=>ok(r.debt)||ok(r.cash));if(!rows.length)return null;const [lo,hi]=range(rows,['debt','fcf','cash']);
  return{rows,draw:(W,pick)=>[200,frame({W,H:200,labels:rows.map(r=>label(r.e,q)),lo,hi,fmt:short,pick,body:(X,Y,cw)=>groupBars(rows,[['debt','var(--f2)'],['fcf','var(--f3)'],['cash','var(--f1)']],X,Y,cw)})],
    say:r=>`${longLabel(r.e,q)}: debt <b>${ok(r.debt)?money(r.debt,f.cur):'—'}</b>, free cash flow <b>${ok(r.fcf)?money(r.fcf,f.cur):'—'}</b>, cash <b>${ok(r.cash)?money(r.cash,f.cur):'—'}</b>`};
}
/* Donuts from the annual report. Slices past the seventh are folded into one, and every share is listed as text */
const SLICE=['var(--f1)','var(--f2)','var(--f3)','var(--f4)','var(--f5)','var(--f6)','var(--f7)'];
function donut(key){return f=>{
  const s=f.seg,part=s?.[key];if(!part?.rows?.length)return null;
  let R=part.rows.map(([n,v])=>({n,v}));const total=R.reduce((t,x)=>t+x.v,0);
  if(R.length>7){const other=x=>/^(all )?others?\b/i.test(x.n),big=R.filter(x=>!other(x)).slice(0,6),rest=R.filter(x=>!big.includes(x));R=[...big,{n:rest.length>1?`Other (${rest.length} smaller)`:rest[0].n,v:rest.reduce((t,x)=>t+x.v,0)}]}
  return{rows:R,custom:pick=>{
    const C=70,r=52,sw=24,L=2*Math.PI*r;let at=0;
    const arcs=R.map((x,i)=>{const len=x.v/total*L,gap=len>4?2:0,o=`<circle data-i="${i}" cx="${C}" cy="${C}" r="${r}" fill="none" stroke-width="${i===pick?sw+6:sw}" stroke-dasharray="${Math.max(.5,len-gap)} ${L}" stroke-dashoffset="${-at}" transform="rotate(-90 ${C} ${C})" style="stroke:${SLICE[i]}"/>`;at+=len;return o}).join('');
    const c=pick!=null?[pct(R[pick].v/total*100),money(R[pick].v,s.cur)]:[money(total,s.cur),'total'];
    return`<div class="fdn"><svg width="140" height="140" viewBox="0 0 140 140" role="img" aria-label="Shares are listed beside the chart">${arcs}${text(C,C+2,c[0],'text-anchor="middle" class="fbig"')}${text(C,C+17,c[1],'text-anchor="middle"')}</svg>
<div class="fdl">${R.map((x,i)=>`<button type="button" data-i="${i}" aria-pressed="${i===pick}"><i style="background:${SLICE[i]}"></i><span>${esc(x.n)}</span><b>${x.v/total<.001?'<0.1%':pct(x.v/total*100)}</b></button>`).join('')}</div></div>
${part.adj?`<p class="note">Shares are before ${money(part.adj,s.cur)} of internal adjustments the company removes from its total.</p>`:''}`}};
}}
const near=(a,b)=>Math.abs(new Date(a)-new Date(b))<16*864e5;
const filing=f=>f.seg?.url?link(f.seg.url,`annual report (${esc(f.seg.form)}) filed with the SEC`):'';
/* What the performance figures rest on, including whether they agree with the company's own filing */
function sources(f,s,q,rows){
  const y=link(yahoo(s,'financials/'),'Yahoo Finance');
  if(q){const n=rows.find(r=>r.src);return n?`Source: ${y}. ${monYr(n.e)} is from the company’s ${link(n.src,'quarterly report (10-Q)')}, because Yahoo doesn’t have it yet`:`Source: ${y}`}
  const g=f.seg,r=g?.rev&&(f.a||[]).find(r=>near(r.e,g.end));if(!ok(r?.rev))return`Source: ${y}`;
  return`Source: ${y}. ${label(r.e)} revenue ${Math.abs(r.rev-g.rev)<=.005*g.rev?'matches':`differs from the ${money(g.rev,g.cur)} in`} the ${filing(f)}`;
}
const isBank=f=>!(f.a||[]).some(r=>ok(r.gp)||ok(r.oi));
const LG={rev:['var(--f1)','Revenue'],ni:['var(--f3)','Net income'],nm:['var(--f2)','Net margin %',1]};
const CHARTS=[
 {id:'perf',t:'Performance',aq:1,make:performance,lg:[LG.rev,LG.ni,LG.nm],src:'financials/',help:()=>'Revenue is everything the company sold. Net income is what was left after every cost. Net margin is net income as a share of revenue.'},
 {id:'conv',t:'Revenue to profit',aq:1,make:conversion,src:'financials/',help:f=>`How revenue turns into net income. Red bars are costs taken out, green bars are gains added, blue bars are what remains at each stage.${isBank(f)?' Banks and insurers don’t report a cost of sales, so their costs are one step.':''}`},
 {id:'rev',t:'Revenue vs forecasts',aq:1,make:revenueVs,lg:[['var(--f1)','Actual'],['ring','Forecast']],src:'analysis/',help:()=>'Hollow circles are the average analyst forecast. Yahoo doesn’t publish past revenue forecasts, so this app saves each one from now on, and future reports will show as a beat (green) or a miss (red).'},
 {id:'eps',t:'Earnings per share vs forecasts',aq:1,make:epsVs,lg:[['var(--up)','Beat'],['var(--dn)','Missed'],['ring','Forecast']],src:'analysis/',help:()=>'Hollow circles are the average analyst forecast just before each report. Yearly figures add up the four quarters on the same basis analysts use, which often leaves out one-off items, so they can differ from the audited annual report.'},
 {id:'div',t:'Dividend history',make:dividends,lg:[['var(--f3)','Dividends per share'],['var(--f2)','Yield %',1]],src:'history/?filter=div',help:()=>'Dividends are counted in the calendar year the stock went ex-dividend, before any tax withheld. Yield is that total divided by the last price of the year.'},
 {id:'biz',t:'Revenue by business',make:donut('biz'),help:()=>'How the company itself divides its revenue in its latest annual report. It changes once a year.'},
 {id:'geo',t:'Revenue by country or region',make:donut('geo'),help:()=>'Where revenue came from, using the countries and regions the company reports. Some count where the customer is based, others where the product was sold or billed.'},
 {id:'debt',t:'Debt and coverage',aq:1,make:debt,lg:[['var(--f2)','Debt'],['var(--f3)','Free cash flow'],['var(--f1)','Cash']],src:'balance-sheet/',help:f=>`Debt includes leases. Free cash flow is cash from operations minus spending on equipment and buildings. Cash leaves out short-term investments.${isBank(f)?' For banks, free cash flow swings with deposits and loans, so it says little about their health.':''}`},
];
function legend(c){return c.lg?`<div class="flg">${c.lg.map(([col,t,ln])=>`<span><i class="${col==='ring'?'ring':ln?'ln':''}"${col==='ring'?'':` style="background:${col}"`}></i>${t}</span>`).join('')}</div>`:''}

/* ---- section ---- */
function render(){
  if(!box||!cur)return;const s=cur,f=DATA[s];
  if(!f){box.innerHTML=`<div class="dsec"><h2>Financials</h2><p class="note">${GOT[s]?`No financial statements for ${esc(s)} yet. Newly listed companies are added over a few days. Funds, warrants and similar listings don’t have any.`:'Financial charts are loading…'}</p></div>`;return}
  const full=Math.floor(box.clientWidth);if(!full)return;width=full;const two=full>=720,W=two?Math.floor((full-32)/2):full;let h='',any=false;
  for(const c of CHARTS){
    let q=!!(c.aq&&MODE[c.id]==='q'),d=c.make(f,q);if(d?.custom){any=true;const k=s+c.id;h+=`<div class="fc" data-c="${c.id}" data-k="${esc(k)}"><div class="fh"><h3>${c.t}</h3><button type="button" class="fq" data-help="${c.id}" aria-expanded="${!!HELP[c.id]}" aria-label="About ${c.t.toLowerCase()}">?</button><span class="fend">Year to ${monYr(f.seg.end)}</span></div>${HELP[c.id]?`<p class="note fhelp">${c.help(f)}</p>`:''}${d.custom(PICK[k]??null)}<p class="fsrc">Source: ${filing(f)}</p></div>`;continue}const other=c.aq&&c.make(f,!q);if(!d&&other){q=!q;d=other}if(!d)continue;any=true;
    const key=s+c.id+(q?'q':'a'),n=d.rows.length,sel=Math.min(PICK[key]??n-1,n-1),[H,svg]=d.draw(W,d.pager?sel:PICK[key]!=null?sel:null),say=d.say(d.rows[sel]);
    h+=`<div class="fc" data-c="${c.id}" data-k="${esc(key)}"><div class="fh"><h3>${c.t}</h3><button type="button" class="fq" data-help="${c.id}" aria-expanded="${!!HELP[c.id]}" aria-label="About ${c.t.toLowerCase()}">?</button>
${c.aq&&other?`<div class="seg"><button type="button" data-m="a" aria-pressed="${!q}">Annual</button><button type="button" data-m="q" aria-pressed="${q}">Quarterly</button></div>`:''}</div>
${HELP[c.id]?`<p class="note fhelp">${c.help(f)}</p>`:''}${c.id==='eps'&&f.nextEarn?`<p class="note">Next report expected ${day(f.nextEarn)}</p>`:''}
${d.pager&&n>1?`<div class="fper" role="group" aria-label="Period">${d.rows.map((r,i)=>`<button type="button" data-i="${i}" aria-pressed="${i===sel}">${label(r.e,q)}</button>`).join('')}</div>`:''}
<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(c.t+'. '+d.rows.map(r=>d.say(r).replace(/<[^>]+>/g,'')).join('. '))}">${svg}</svg>${legend(c)}
<p class="fsay" aria-live="polite">${say}</p><p class="fsrc">${c.src==='financials/'?sources(f,s,q,d.rows):`Source: ${link(yahoo(s,c.src),'Yahoo Finance')}`}</p></div>`;
  }
  const foreign=f.cur&&f.cur!=='USD';
  box.innerHTML=any?`<div class="dsec fin"><h2>Financials</h2><p class="note">Tap a chart to read a period.${foreign?` Company figures are in ${esc(f.cur)}, the currency it reports in; earnings and dividends per share are in ${esc(f.eps?.cur||f.div?.cur||'USD')}.`:''} Updated ${new Date(f.at*1000).toLocaleDateString('en-US',{month:'short',day:'numeric'})}, and again after each earnings report.${f.pend?` The latest quarter has been reported. ${f.q?.at(-1)?.src?'Its debt and cash flow':'Its full statements'} will appear once Yahoo has them.`:''}</p><div class="fgrid2${two?' two':''}">${h}</div>${f.seg?.acc&&!f.seg.biz&&!f.seg.geo?`<p class="note">Its ${filing(f)} has no split of revenue by business or country that adds up to the total, so none is shown.</p>`:''}</div>`:'';
}
async function load(s){
  if(GOT[s]&&Date.now()-GOT[s]<STALE||location.protocol==='file:'&&(GOT[s]=1))return;
  if(load[s])return;load[s]=1;
  try{const r=await fetch(`https://raw.githubusercontent.com/${REPO}/financials/fin/${encodeURIComponent(s)}.json`);
    if(r.ok)put(s,await r.json(),true);if(r.ok||r.status===404)GOT[s]=Date.now();else GOT[s]??=Date.now()-STALE+6e4}
  catch(e){GOT[s]=Date.now()-STALE+6e4}   // offline: try again in a minute
  delete load[s];if(cur===s)render();
}
function put(s,f,quiet){const o=DATA[s];if(f&&Array.isArray(f.a)&&f.a.length){const n=o?.at>f.at?o:f;DATA[s]=n.seg?n:{...n,seg:(o||f).seg||f.seg}}if(!quiet&&cur===s)render()}
function click(e){
  const c=e.target.closest('.fc');if(!c)return;const id=c.dataset.c,t=e.target.closest('[data-m],[data-help],[data-i]');if(!t)return;
  if(t.dataset.m)MODE[id]=t.dataset.m;else if(t.dataset.help)HELP[id]=!HELP[id];else{const i=+t.dataset.i,k=c.dataset.k;PICK[k]=(id==='biz'||id==='geo')&&PICK[k]===i?null:i}
  const sel=t.dataset.m?`[data-m="${t.dataset.m}"]`:t.dataset.help?'.fq':t.tagName==='BUTTON'?`button[data-i="${t.dataset.i}"]`:'';
  render();if(sel)box.querySelector(`.fc[data-c="${id}"] ${sel}`)?.focus({preventScroll:true});
}
function mount(el,s){if(!el)return;box=el;cur=s;el.onclick=click;render();load(s)}
addEventListener('resize',()=>{if(box?.isConnected&&Math.floor(box.clientWidth)!==width)render()});
document.head.insertAdjacentHTML('beforeend',`<style>
.fin,.fin svg{--f1:light-dark(#257de0,#338ced);--f2:light-dark(#f47230,#e76624);--f3:light-dark(#00b894,#00a888);--f4:light-dark(#f2a600,#d28e05);--f5:light-dark(#ee7fac,#e24d8b);--f6:light-dark(#008a17,#0aac23);--f7:light-dark(#6a4ce2,#9887ef)}
.fc{padding:14px 0 12px;border-bottom:1px solid var(--line)}.fc:last-child{border-bottom:0}
.fgrid2.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 32px}.two .fc:nth-last-child(2):nth-child(odd){border-bottom:0}
.fh{display:flex;align-items:center;gap:8px;margin-bottom:8px;min-height:40px}.fh h3{font-size:15px;font-weight:600;margin:0;line-height:1.25}.fh .seg{margin-left:auto;flex:none}
.fq{flex:none;width:20px;height:20px;border:0;border-radius:50%;background:var(--panel2);color:var(--mute);font-size:12px;font-weight:700;padding:0;position:relative}.fq::after{content:"";position:absolute;inset:-11px}
.fc svg{display:block;width:100%;overflow:visible;touch-action:pan-y}.fc svg [data-i]{cursor:pointer}
.fc svg text{font-size:11px;fill:var(--mute)}.fc svg text.fval{fill:var(--ink);font-weight:500;font-size:10.5px}.fc svg text.fsm{font-size:10px}
.fgrid{stroke:currentColor;stroke-opacity:.1;stroke-dasharray:3 4}.fzero{stroke:currentColor;stroke-opacity:.45}.flink{stroke:currentColor;stroke-opacity:.35;stroke-dasharray:3 3}
.fpick{fill:currentColor;fill-opacity:.06}.fdot{stroke:var(--bg);stroke-width:1.5}.fest{fill:none;stroke:var(--mute);stroke-width:2}
.flg{display:flex;flex-wrap:wrap;justify-content:center;gap:4px 14px;font-size:12px;color:var(--mute);margin-top:8px}.flg span{display:flex;align-items:center;gap:5px}
.flg i{width:9px;height:9px;border-radius:50%}.flg i.ln{width:14px;height:3px;border-radius:2px}.flg i.ring{border:2px solid var(--mute)}
.fsay{font-size:13px;margin:8px 0 0;color:var(--mute);min-height:38px}.fsay b{color:var(--ink);font-weight:600}.fsrc{font-size:11.5px;color:var(--mute);margin:4px 0 0}.fsrc a{color:inherit}
.fend{margin-left:auto;font-size:12px;color:var(--mute)}.fc svg text.fbig{font-size:15px;font-weight:600;fill:var(--ink)}
.fdn{display:flex;align-items:center;gap:14px}.fc .fdn svg{width:140px;flex:none}.fdl{flex:1}.fdl button{display:flex;align-items:center;gap:8px;width:100%;border:0;background:none;text-align:left;padding:5px 6px;min-height:32px;border-radius:8px;font-size:12.5px;line-height:1.25}.fdl button[aria-pressed=true]{background:var(--panel2)}.fdl i{flex:none;width:9px;height:9px;border-radius:50%}.fdl span{flex:1;overflow-wrap:anywhere}.fdl b{font-weight:600}
.fc .fhelp{margin:0 0 8px}.fper{display:flex;gap:4px;overflow-x:auto;margin-bottom:6px}.fper button{border:0;background:none;color:var(--mute);font-size:12px;font-weight:600;padding:0 8px;min-height:32px;border-radius:8px;white-space:nowrap}.fper button[aria-pressed=true]{background:var(--panel2);color:var(--ink)}
</style>`);
return{mount,put};
})();
