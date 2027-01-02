const $=id=>document.getElementById(id), sleep=ms=>new Promise(r=>setTimeout(r,ms));
const f=(x,d=2)=>x==null||isNaN(x)?'--':Number(x).toFixed(d);
const tm=ms=>ms?new Date(ms).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'}):'--';
const unskel=el=>el.classList.remove('skel');
async function api(url,opt){let r;try{r=await fetch(url,opt)}catch(e){throw new Error('Cannot reach the Markora server. Make sure it is running (start.bat), then try again.')}if(r.status===401){location.href='/login';throw new Error('signed out')}return r}
async function jget(url){return (await api(url)).json()}
async function jpost(url){const r=await api(url,{method:'POST'});const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.detail||('Server error ('+r.status+'). Please try again.'));return j}
function toast(msg,kind){const t=document.createElement('div');t.className='toast '+(kind||'');t.innerHTML=msg;$('toasts').appendChild(t);setTimeout(()=>{t.style.opacity=0;t.style.transition='.4s';setTimeout(()=>t.remove(),400)},5200)}

/* ---------- chart ---------- */
const chart=LightweightCharts.createChart($('chart'),{layout:{background:{color:'transparent'},textColor:Theme.cv('mu')},grid:{vertLines:{color:Theme.cv('grid')},horzLines:{color:Theme.cv('grid')}},timeScale:{timeVisible:true,borderColor:Theme.cv('bd')},rightPriceScale:{borderColor:Theme.cv('bd')},crosshair:{mode:0},autoSize:true});
const cs=chart.addCandlestickSeries({upColor:'#22c55e',downColor:'#ef4444',borderVisible:false,wickUpColor:'#22c55e',wickDownColor:'#ef4444'});
const l7=chart.addLineSeries({color:'#f5c518',lineWidth:1,priceLineVisible:false,lastValueVisible:false});
const l25=chart.addLineSeries({color:'#4da3ff',lineWidth:1,priceLineVisible:false,lastValueVisible:false});

function applyChartTheme(){
 const cv=Theme.cv;
 chart.applyOptions({layout:{textColor:cv('mu')},grid:{vertLines:{color:cv('grid')},horzLines:{color:cv('grid')}},timeScale:{borderColor:cv('bd')},rightPriceScale:{borderColor:cv('bd')}});
 cs.applyOptions({upColor:cv('g'),downColor:cv('r'),wickUpColor:cv('g'),wickDownColor:cv('r')});
 l7.applyOptions({color:cv('y')});l25.applyOptions({color:cv('ac')});
}
let lines=[],lineSig='';
function setLines(spec){const sig=JSON.stringify(spec);if(sig===lineSig)return;lineSig=sig;lines.forEach(l=>cs.removePriceLine(l));lines=spec.map(x=>cs.createPriceLine({price:x.p,color:(x.c==='#e8ecf3'?Theme.cv('tx'):x.c),lineStyle:x.s??2,lineWidth:1,title:x.t}))}
async function loadChart(){try{const c=await jget('/api/candles');if(!c.length)return;
 cs.setData(c.map(x=>({time:x.time,open:x.open,high:x.high,low:x.low,close:x.close})));
 l7.setData(c.map(x=>({time:x.time,value:x.ema7})));l25.setData(c.map(x=>({time:x.time,value:x.ema25})))}catch(e){}}

/* ---------- live websocket ---------- */
let lastWs=0,ws,prev=null,wsTry=0,symLower='ethusdc';
const WS_BASES=['wss://fstream.binance.com/market/ws/','wss://fstream.binance.com/ws/'];
function connectWs(){
 ws=new WebSocket(WS_BASES[wsTry%2]+symLower+'@kline_15m');
 clearTimeout(window.wsT);window.wsT=setTimeout(()=>{if(Date.now()-lastWs>4000){wsTry++;ws.close()}},4000);
 ws.onmessage=e=>{const k=JSON.parse(e.data).k;lastWs=Date.now();
  const px=parseFloat(k.c),el=$('price');unskel(el);el.textContent=f(px);
  if(prev!==null)el.style.color=px>prev?'var(--g)':px<prev?'var(--r)':'';prev=px;
  cs.update({time:Math.floor(k.t/1000),open:+k.o,high:+k.h,low:+k.l,close:+k.c});
  $('live').textContent='LIVE';$('live').className='chip live'};
 ws.onclose=()=>{clearTimeout(window.wsT);$('live').textContent='polling';$('live').className='chip';setTimeout(connectWs,2000)};
 ws.onerror=()=>ws.close();
}

/* ---------- render state ---------- */
let lastLv=null,lastLvPrice=null;
function paintSR(){if(!lastLv)return;const on=SR.on();$('srbody').innerHTML=SR.html(lastLv,lastLvPrice)+(on?SR.setupsHtml(lastLv.setups):'');SR.draw(cs,lastLv,on)}
SR.bind($('srtog'),()=>{SR.reset();paintSR()});
let lastHistId=null,lastTradeId=null,lastPlan=null,firstState=true;
function renderState(s){
 const sc=$('srcchip'),ps=s.price_source||'';if(ps&&!/^Binance/.test(ps)){sc.textContent='Data: '+ps;sc.title='Binance is limiting this server, so candles come from a backup exchange. Prices can differ slightly from Binance.';sc.style.display=''}else sc.style.display='none';
 $('sym').textContent=s.symbol;
 if(Date.now()-lastWs>3000&&s.price!=null){unskel($('price'));$('price').textContent=f(s.price)}
 $('stale').style.display=s.stale?'block':'none';
 $('paused').style.display=s.indicators_paused?'block':'none';
 $('age').textContent=s.timestamp?'updated '+new Date(s.timestamp).toLocaleTimeString():'--';
 $('mode').textContent=s.plan&&s.plan.scalp?'Scalp mode':'Standard mode';
 const i=s.indicators;
 if(i){['t-rsi','t-macd','t-atr','t-vol','t-trend'].forEach(id=>unskel($(id)));
  $('t-rsi').textContent=f(i.rsi,1);$('t-rsim').style.left=Math.max(0,Math.min(100,i.rsi))+'%';
  $('t-macd').textContent=(i.macd_hist>0?'+':'')+f(i.macd_hist,2);$('t-macd').className='v '+(i.macd_hist>0?'pos':'neg');
  $('t-atr').textContent=f(i.atr,2)+' pts';
  const vr=i.volume_avg10?i.volume/i.volume_avg10*100:0;$('t-vol').textContent=f(vr,0)+'%';$('t-vol').className='v '+(vr>100?'pos':'');
 }
 if(s.plan){$('t-trend').textContent=s.plan.trend.direction;$('t-trend').className='v '+(s.plan.trend.direction==='UPTREND'?'pos':s.plan.trend.direction==='DOWNTREND'?'neg':'')}
 const g=s.signal,o=s.outlook;
 const lean=g&&g.signal==='WAIT'&&o&&o.bias!=='NEUTRAL';
 $('signal').textContent=lean?'LEAN '+o.bias:(g?g.signal:'WAIT');$('signal').className='signal '+(lean?'LEAN':(g?g.signal:'WAIT'));
 $('reason').textContent=g?(lean?'Not a full signal yet: ':'')+g.reason:(s.errors||[]).join(' | ')||'Waiting for data...';
 $('sigtime').textContent=s.timestamp?new Date(s.timestamp).toLocaleTimeString():'--';
 const cf=o?o.strength:0;$('conf').textContent=o?cf+'%':'--';
 const rc=$('ringc');rc.style.strokeDashoffset=289*(1-cf/100);rc.style.stroke=cf>=95?'#22c55e':cf>=75?'#84cc16':cf>=50?'#eab308':'#ef4444';
 if(g){const V=g.votes,nm={price_vs_ema7:'Price vs EMA7',ema7_vs_ema25:'EMA7 vs EMA25',macd_hist:'MACD',rsi_direction:'RSI direction'};
  $('votes').innerHTML=Object.keys(nm).map(k=>`<span class="vote ${V[k]>0?'up':'dn'}">${V[k]>0?'&#9650;':'&#9660;'} ${nm[k]}</span>`).join('')+
   `<span class="vote ${g.volume_ok?'up':''}">Volume ${g.volume_ok?'OK':'low'}</span><span class="vote">News ${s.news.label}</span>`}
 // news / mood
 const n=s.news;$('news').textContent=n.label.toUpperCase()+(n.score!=null?' ('+f(n.score)+')':'');
 $('news').className=n.label==='bullish'?'pos':n.label==='bearish'?'neg':'';
 $('newserr').textContent=n.error?(n.error.includes('token')?'Add your CryptoPanic token in config.json to enable news.':n.error):'';
 $('heads').innerHTML=(n.headlines||[]).map(h=>`<div class="hl">&bull; <a href="${esc(safeUrl(h.url))}" target="_blank" rel="noopener noreferrer">${esc(h.title)}</a></div>`).join('');
 const fg=s.fear_greed;
 if(fg&&fg.value!=null){$('fgv').textContent=fg.value+' ('+fg.label+')';$('fgg').style.left=fg.value+'%';
  $('fgchip').textContent='Fear & Greed '+fg.value;$('fgchip').className='chip '+(fg.value<25||fg.value>75?'warn':'');
  const w=$('fng');if(fg.value<25||fg.value>75){w.style.display='block';w.textContent='Extreme market mood: Fear & Greed is '+fg.value+' ('+fg.label+'). Expect larger, faster moves.'}else w.style.display='none'}
 renderPaper(s.paper);
 if(i&&i.levels){lastLv=i.levels;lastLvPrice=i.price;paintSR()}
 // chart lines: running trade else active plan
 const t=s.paper&&s.paper.trade,sp=[];  // dashboard chart = the bot's paper trades only (your own trade lives on /my-trade)
 if(t){sp.push({p:t.entry,c:'#e8ecf3',t:t.status==='OPEN'?'ENTRY':'LIMIT'},{p:t.stop_loss,c:'#ef4444',t:'SL'},{p:t.take_profit,c:'#22c55e',t:'TP'})}
 else if(lastPlan&&lastPlan.action&&lastPlan.action!=='NO TRADE'&&lastPlan.stop_loss!=null){   // only a plan that passed the confidence gate
  sp.push({p:lastPlan.entry,c:'#e8ecf3',t:(lastPlan.action.startsWith('BUY')?'BUY':'SELL')+' ENTRY'},{p:lastPlan.stop_loss,c:'#ef4444',t:'STOP LOSS'},{p:lastPlan.exit_tp,c:'#22c55e',t:'TARGET'})}
 setLines(sp);
 firstState=false;
}
function renderPaper(P){
 if(!P)return;const t=P.trade,st=P.stats;
 $('ptstats').textContent=st.trades+' closed | win '+st.win_rate+'% | '+(st.total_pnl_usd>=0?'+':'')+'$'+st.total_pnl_usd;
 if(t){$('ptbox').style.display='block';$('ptempty').style.display='none';
  $('pttitle').textContent=t.side+' - '+t.status;
  $('ptpnl').innerHTML='<span class="'+(t.pnl_usd>=0?'pos':'neg')+'">'+(t.pnl_usd>=0?'+':'')+'$'+t.pnl_usd+' <small>('+t.pnl_pct+'%)</small></span>';
  $('ptlv').textContent='Entry '+f(t.entry)+' | SL '+f(t.stop_loss)+' | TP '+f(t.take_profit)+' | Now '+f(t.last_price);
  $('ptby').textContent=(t.status==='PENDING'?'waiting for entry until ':'auto-closes by ')+tm(t.exit_by_ms)}
 else{$('ptbox').style.display='none';$('ptempty').style.display='block'}
 $('pthist').innerHTML=P.history.map(r=>`<tr><td>${r.closed.slice(5,16)}</td><td>${esc(r.side)}</td><td>${f(r.entry)}</td><td>${f(r.exit)}</td><td class="${r.pnl_usd>=0?'pos':'neg'}">${r.pnl_usd}</td><td>${esc(r.reason)}</td></tr>`).join('');
 $('pthist-empty').style.display=P.history.length?'none':'block';
 // toast when a trade closes
 const h=P.history[0];
 if(h&&h.id!==lastHistId){if(lastHistId!==null||!firstState){if(lastHistId!==null)toast('<b>Trade closed</b> ('+esc(h.side)+')<br>'+esc(h.reason)+'<br><b class="'+(h.pnl_usd>=0?'pos':'neg')+'">'+(h.pnl_usd>=0?'+':'')+'$'+h.pnl_usd+'</b>',h.pnl_usd>=0?'good':'badt')}lastHistId=h.id}
 else if(!h&&lastHistId===null)lastHistId=0;
}
function renderPlan(P){
 lastPlan=P;$('planempty').style.display='none';$('planbody').style.display='block';
 $('pstamp').textContent=new Date().toLocaleTimeString();
 $('p-trend').textContent=P.trend.direction+' ('+P.trend.strength+')';
 $('p-act').textContent=P.action;$('p-act').className=P.action.startsWith('BUY')?'pos':P.action.startsWith('SELL')?'neg':'';
 const ok=P.action!=='NO TRADE';
 $('ladder').style.display=ok?'block':'none';
 $('p-conf').textContent=P.confidence+'% - '+P.confidence_level;
 $('p-sr').textContent=f(P.support)+' / '+f(P.resistance);
 $('p-srnotes').innerHTML=(P.sr_notes||[]).map(n=>'&bull; '+esc(n)).join('<br>');$('p-note').textContent=P.note||'';$('p-inv').textContent=ok&&P.invalid_if?'Invalid if '+P.invalid_if+'.':'';
 if(ok){$('l-tp').textContent=f(P.exit_tp);$('l-en').textContent=f(P.entry);$('l-sl').textContent=f(P.stop_loss);
  $('l-tpd').textContent='('+(P.exit_tp>=P.entry?'+':'')+f(P.exit_tp-P.entry)+')';$('l-sld').textContent='('+(P.stop_loss>=P.entry?'+':'')+f(P.stop_loss-P.entry)+')';
  $('p-enter').textContent=(P.active?'NOW':tm(P.enter_at_ms))+' - '+P.enter_mode;
  $('p-exit').textContent=tm(P.exit_by_ms)+' (max '+P.max_hold_minutes+' min'+(P.scalp?', scalp':'')+')';
  $('p-rr').textContent='1 : '+P.risk_reward;$('p-size').textContent='$'+P.risk_amount+' risk / '+P.position_size+' ETH ($'+P.position_value+')'}
 else{['p-enter','p-exit','p-rr','p-size'].forEach(i=>$(i).textContent='--')}
}

/* ---------- polling ---------- */
async function tick(){try{renderState(await jget('/api/state'))}catch(e){}}
async function loadLog(){try{const l=await jget('/api/log?limit=20');
 $('log').innerHTML=l.map(r=>`<tr><td>${r.time.slice(11,19)}</td><td class="${r.signal==='BUY'?'pos':'neg'}">${esc(r.signal)}</td><td>${f(r.price)}</td><td>${f(r.stop_loss)}</td><td>${f(r.take_profit)}</td><td>${esc(r.reason)}</td></tr>`).join('');
 $('log-empty').style.display=l.length?'none':'block'}catch(e){}}

/* ---------- modals ---------- */
const open=id=>$(id).classList.add('on'), close=id=>$(id).classList.remove('on');
function ask(title,text,yes,no){return new Promise(res=>{$('cf-t').textContent=title;$('cf-p').innerHTML=text;$('cf-yes').textContent=yes;$('cf-no').textContent=no;
 const done=v=>{close('ov-cf');res(v)};$('cf-yes').onclick=()=>done(true);$('cf-no').onclick=()=>done(false);open('ov-cf')})}

const STEPS=[['candles','Fetching 15m candles from Binance'],['indicators','Computing EMA, MACD, RSI, ATR'],['context','Reading news sentiment and market mood'],['score','Scoring trend votes, volume and confidence'],['plan','Building the trade plan']];
const CHECK='<svg width="12" height="12" viewBox="0 0 16 16"><path d="M3 8.5l3.2 3L13 4.5" stroke="currentColor" stroke-width="2.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>';
function stepMark(id,st,detail,ms){const el=$('st-'+id);if(!el)return;el.className='stp '+st;
 el.querySelector('.ic').innerHTML=st==='run'?'<span class="spin"></span>':st==='ok'?CHECK:st==='bad'?'&times;':'';
 if(detail!=null)el.querySelector('small').textContent=detail;if(ms!=null)el.querySelector('.ms').textContent=ms+' ms'}

async function runPredict(){
 $('an-steps').innerHTML=STEPS.map(([id,l])=>`<div class="stp" id="st-${id}"><span class="ic"></span><div>${l}<small></small></div><span class="ms"></span></div>`).join('');
 $('an-res').style.display='none';$('an-acts').innerHTML='';$('an-bar').style.width='0';$('an-sub').textContent='The bot is running a fresh analysis on live Binance data.';
 open('ov-an');let done=0,final=null,err=null;
 try{
  const res=await api('/api/predict',{method:'POST'});const rd=res.body.getReader(),dec=new TextDecoder();let buf='';
  while(true){const {value,done:fin}=await rd.read();if(fin)break;buf+=dec.decode(value,{stream:true});
   let nl;while((nl=buf.indexOf('\n'))>=0){const line=buf.slice(0,nl).trim();buf=buf.slice(nl+1);if(!line)continue;const ev=JSON.parse(line);
    if(ev.status==='start')stepMark(ev.id,'run');
    else if(ev.status==='done'&&ev.id!=='result'){await sleep(350);stepMark(ev.id,'ok',ev.detail,ev.ms);done++;$('an-bar').style.width=(done/STEPS.length*100)+'%'}
    else if(ev.id==='result')final=ev;else if(ev.status==='error')err=ev.detail}}
 }catch(e){err=e.message}
 if(err||!final){const run=STEPS.find(([id])=>$('st-'+id).classList.contains('run'));if(run)stepMark(run[0],'bad',err||'Analysis failed');
  $('an-sub').textContent='Analysis failed.';$('an-acts').innerHTML='<button class="btn plain" id="an-close">Close</button>';$('an-close').onclick=()=>close('ov-an');return}
 const P=final.plan;renderPlan(P);tick();
 const ok=P.action!=='NO TRADE';
 $('an-sub').textContent='Analysis complete in '+final.total_ms+' ms.';
 $('an-res').style.display='block';
 $('an-res').innerHTML=ok?`<b class="${P.action.startsWith('BUY')?'pos':'neg'}">${P.action}</b> &middot; confidence ${P.confidence}% (${P.confidence_level})<br><span class="hl">Entry ${f(P.entry)} &middot; TP ${f(P.exit_tp)} &middot; SL ${f(P.stop_loss)} &middot; exit by ${tm(P.exit_by_ms)}</span>`
  :`<b>No trade right now</b><br><span class="hl">${P.note||''}</span>`;
 let started=false;
 if(ok&&$('auto').checked){try{await jpost('/api/trade/open');started=true;toast('<b>Paper trade started</b><br>'+P.action+' @ '+f(P.entry),'good');tick()}catch(e){toast('Could not start trade: '+esc(e.message),'badt')}}
 const acts=$('an-acts');
 if(ok&&!started){acts.innerHTML='<button class="btn plain" id="an-close">Close</button><button class="btn" id="an-go">Start paper trade</button>';
  $('an-go').onclick=async()=>{try{await jpost('/api/trade/open');toast('<b>Paper trade started</b>','good');tick()}catch(e){toast(esc(e.message),'badt')}close('ov-an')}}
 else acts.innerHTML='<button class="btn" id="an-close">Done</button>';
 $('an-close').onclick=()=>close('ov-an');
}

$('nbtn').onclick=async()=>{
 const b=$('nbtn');b.disabled=true;
 try{const cur=(await jget('/api/trade')).trade;
  if(cur){const pnl=cur.status==='OPEN'?`Current P&amp;L: <b class="${cur.pnl_usd>=0?'pos':'neg'}">${cur.pnl_usd>=0?'+':''}$${cur.pnl_usd}</b>.`:'It is still waiting for its entry price.';
   const yes=await ask('A trade is still running',`Your <b>${cur.side}</b> paper trade @ ${f(cur.entry)} has not finished. ${pnl}<br><br>Close it now at the market price and predict the next trade?`,'Close it and predict next','Keep it');
   if(!yes){b.disabled=false;return}await jpost('/api/trade/close');tick()}
  await runPredict();
 }catch(e){toast(esc(e.message),'badt')}
 b.disabled=false;
};
$('closeNow').onclick=async()=>{if(await ask('Close trade now?','Close the running paper trade at the current market price?','Close trade','Keep it')){try{await jpost('/api/trade/close');tick()}catch(e){toast(esc(e.message),'badt')}}};
$('logout').onclick=async()=>{await fetch('/api/logout',{method:'POST'});location.href='/login'};
document.querySelectorAll('.tab').forEach(t=>t.onclick=()=>{document.querySelectorAll('.tab').forEach(x=>x.classList.remove('on'));t.classList.add('on');$('tab-paper').style.display=t.dataset.t==='paper'?'block':'none';$('tab-log').style.display=t.dataset.t==='log'?'block':'none'});

/* ---------- start ---------- */
applyChartTheme();window.addEventListener('themechange',()=>{applyChartTheme();lineSig='';SR.reset();paintSR();tick()});
(async()=>{try{const me=await jget('/api/me');$('user').textContent=me.user;symLower=me.symbol.toLowerCase()}catch(e){return}
 connectWs();await tick();loadChart();loadLog();
 setInterval(tick,1000);setInterval(loadChart,5000);setInterval(loadLog,15000)})();
