const $=id=>document.getElementById(id), f=(x,d=2)=>x==null||isNaN(x)?'--':Number(x).toFixed(d);
const tm=ms=>ms?new Date(ms).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'}):'--';
async function api(url,opt){let r;try{r=await fetch(url,opt)}catch(e){throw new Error('Cannot reach the Markora server. Make sure it is running (start.bat), then try again.')}if(r.status===401){location.href='/login';throw new Error('signed out')}return r}
async function jget(u){return (await api(u)).json()}
async function jpost(u,body){const r=await api(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.detail||('Server error ('+r.status+'). Please try again.'));return j}
function toast(msg,kind){const t=document.createElement('div');t.className='toast '+(kind||'');t.innerHTML=msg;$('toasts').appendChild(t);setTimeout(()=>{t.style.opacity=0;t.style.transition='.4s';setTimeout(()=>t.remove(),400)},5200)}

/* ---------- chart ---------- */
const chart=LightweightCharts.createChart($('chart'),{layout:{background:{color:'transparent'},textColor:Theme.cv('mu')},grid:{vertLines:{color:Theme.cv('grid')},horzLines:{color:Theme.cv('grid')}},timeScale:{timeVisible:true,borderColor:Theme.cv('bd')},rightPriceScale:{borderColor:Theme.cv('bd')},autoSize:true});
const cs=chart.addCandlestickSeries({upColor:'#22c55e',downColor:'#ef4444',borderVisible:false,wickUpColor:'#22c55e',wickDownColor:'#ef4444'});
const l7=chart.addLineSeries({color:'#f5c518',lineWidth:1,priceLineVisible:false,lastValueVisible:false});
const l25=chart.addLineSeries({color:'#4da3ff',lineWidth:1,priceLineVisible:false,lastValueVisible:false});

function applyChartTheme(){
 const cv=Theme.cv;
 chart.applyOptions({layout:{textColor:cv('mu')},grid:{vertLines:{color:cv('grid')},horzLines:{color:cv('grid')}},timeScale:{borderColor:cv('bd')},rightPriceScale:{borderColor:cv('bd')}});
 cs.applyOptions({upColor:cv('g'),downColor:cv('r'),wickUpColor:cv('g'),wickDownColor:cv('r')});
 l7.applyOptions({color:cv('y')});l25.applyOptions({color:cv('ac')});
}
let lines=[],lineSig='',markerSig='',curTrade=null,lastLv=null;
SR.bind($('srtog'),()=>{SR.reset();SR.draw(cs,lastLv,SR.on())});
function drawTrade(t){
 const sig=t?[t.id,t.entry,t.take_profit,t.stop_loss].join('|'):'';
 if(sig!==lineSig){lineSig=sig;lines.forEach(l=>cs.removePriceLine(l));lines=[];
  if(t)lines=[cs.createPriceLine({price:t.entry,color:Theme.cv('tx'),lineStyle:0,lineWidth:2,title:'ENTRY'}),
   cs.createPriceLine({price:t.take_profit,color:'#22c55e',lineStyle:2,lineWidth:2,title:'TARGET'}),
   cs.createPriceLine({price:t.stop_loss,color:'#ef4444',lineStyle:2,lineWidth:2,title:'STOP'})]}
 // entry arrow on the candle the trade started in (if that candle is on the chart)
 const m=t&&t.opened_ms?Math.floor(t.opened_ms/1000/900)*900:0, ms=t?t.id+':'+m:'';
 if(ms!==markerSig||true){markerSig=ms;try{cs.setMarkers(m?[{time:m,position:t.side==='LONG'?'belowBar':'aboveBar',color:t.side==='LONG'?'#22c55e':'#ef4444',shape:t.side==='LONG'?'arrowUp':'arrowDown',text:t.side+' @ '+f(t.entry)}]:[])}catch(e){}}
}
async function loadChart(){try{const c=await jget('/api/candles');if(!c.length)return;
 cs.setData(c.map(x=>({time:x.time,open:x.open,high:x.high,low:x.low,close:x.close})));
 l7.setData(c.map(x=>({time:x.time,value:x.ema7})));l25.setData(c.map(x=>({time:x.time,value:x.ema25})));
 drawTrade(curTrade)}catch(e){}}

/* ---------- live websocket ---------- */
let lastWs=0,ws,prev=null,wsTry=0,symLower='ethusdc',livePrice=null;
const WS_BASES=['wss://fstream.binance.com/market/ws/','wss://fstream.binance.com/ws/'];
function connectWs(){
 ws=new WebSocket(WS_BASES[wsTry%2]+symLower+'@kline_15m');
 clearTimeout(window.wsT);window.wsT=setTimeout(()=>{if(Date.now()-lastWs>4000){wsTry++;ws.close()}},4000);
 ws.onmessage=e=>{const k=JSON.parse(e.data).k;lastWs=Date.now();
  const px=parseFloat(k.c),el=$('price');livePrice=px;el.textContent=f(px);
  if(prev!==null)el.style.color=px>prev?'var(--g)':px<prev?'var(--r)':'';prev=px;
  cs.update({time:Math.floor(k.t/1000),open:+k.o,high:+k.h,low:+k.l,close:+k.c});
  $('live').textContent='LIVE';$('live').className='chip live'};
 ws.onclose=()=>{clearTimeout(window.wsT);$('live').textContent='polling';$('live').className='chip';setTimeout(connectWs,2000)};
 ws.onerror=()=>ws.close();
}

/* ---------- render ---------- */
let lastHistId=null,firstLoad=true;
function render(S){
 if(Date.now()-lastWs>3000&&S.price!=null)$('price').textContent=f(S.price);
 const t=S.trade,a=S.analysis;curTrade=t;
 $('formcard').style.display=t?'none':'block';$('livecard').style.display=t?'block':'none';
 $('nolive').style.display=t?'none':'inline';
 drawTrade(t);lastLv=S.levels||null;SR.draw(cs,lastLv,SR.on());
 if(t){
  $('l-side').textContent=t.side;$('l-side').className='badge '+t.side;
  const up=t.pnl_usd>=0;
  $('l-pnl').innerHTML='<span class="'+(up?'pos':'neg')+'">'+(up?'+':'')+'$'+t.pnl_usd+' <small>('+t.pnl_pct+'%)</small></span>';
  $('l-entry').textContent=f(t.entry);$('l-target').textContent=f(t.take_profit);$('l-stop').textContent=f(t.stop_loss);
  $('l-price').textContent=f(t.last_price);$('l-size').textContent=t.size+' ETH / '+new Date(t.opened_ms).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});
  $('l-updated').textContent='updated '+new Date().toLocaleTimeString();
  if(a){const v=$('verdict');v.className='verdict '+a.tone;
   $('v-text').textContent=a.verdict;$('v-text').className='v '+(a.tone==='good'?'pos':a.tone==='bad'?'neg':'');
   $('v-reason').textContent=a.reason;$('l-dot').style.left=a.progress+'%';
   const b=$('v-bar');b.style.width=a.confidence+'%';b.style.background=a.confidence>=75?'#22c55e':a.confidence>=50?'#eab308':'#ef4444';
   $('v-factors').innerHTML=(a.factors||[]).map(x=>'<span class="vote '+(x.points>=x.max*0.6?'up':x.points<=x.max*0.3?'dn':'')+'">'+x.label+' '+x.points+'/'+x.max+'</span>').join('');
   const E=t.entry_check,cls=(v,hi)=>hi?(v>=70?'neg':v>=40?'':'pos'):(v>=75?'pos':v<50?'neg':'');
   const lv=(v,l,hi)=>'<span class="'+cls(v,hi)+'">'+v+'% <small>'+l+'</small></span>';
   const dl=(n,o,hiBad)=>{const d=n-o;if(d===0)return '<span class="mu">no change</span>';const bad=hiBad?d>0:d<0;return '<span class="'+(bad?'neg':'pos')+'">'+(d>0?'&#9650; +':'&#9660; ')+d+' pts</span>'};
   $('v-conf').innerHTML=lv(a.confidence,a.confidence_level,false);
   $('v-p').innerHTML=a.p_target==null?'--':'<span class="'+cls(a.p_target,false)+'">'+a.p_target+'%</span>';
   $('v-close').innerHTML=lv(a.close_confidence,a.close_level,true);
   if(E){$('e-conf').innerHTML=lv(E.confidence,E.confidence_level,false);$('e-p').innerHTML=E.p_target==null?'--':E.p_target+'%';
    $('e-close').innerHTML=lv(E.close_confidence,E.close_level,true);
    $('d-conf').innerHTML=dl(a.confidence,E.confidence,false);$('d-p').innerHTML=a.p_target==null?'--':dl(a.p_target,E.p_target,false);
    $('d-close').innerHTML=dl(a.close_confidence,E.close_confidence,true)}
   else{['e-conf','e-p','e-close','d-conf','d-p','d-close'].forEach(i=>$(i).textContent='n/a')}
   $('v-exit').textContent=a.predicted_exit?(a.predicted_exit==='TARGET'?'Target '+f(a.target):'Stop '+f(a.stop))+' (more likely)':(a.verdict==='CLOSE NOW'?'Now':'--');
   $('v-eta').textContent=a.eta_minutes!=null?'about '+a.eta_minutes+' min':'--';
   $('v-notes').innerHTML=(a.notes||[]).map(n=>'&bull; '+esc(n)).join('<br>')}
 }
 const st=S.stats;
 $('s-n').textContent=st.trades;$('s-w').textContent=st.win_rate+'%';
 $('s-pts').innerHTML='<span class="'+(st.total_points>=0?'pos':'neg')+'">'+(st.total_points>=0?'+':'')+st.total_points+'</span>';
 $('s-usd').innerHTML='<span class="'+(st.total_pnl_usd>=0?'pos':'neg')+'">'+(st.total_pnl_usd>=0?'+':'')+'$'+st.total_pnl_usd+'</span>';
 $('hist').innerHTML=S.history.map(r=>{const pts=(r.side==='LONG'?1:-1)*(r.exit-r.entry);return `<tr><td>${r.closed.slice(5,16)}</td><td>${esc(r.side)}</td><td>${f(r.entry)}</td><td>${f(r.exit)}</td><td class="${pts>=0?'pos':'neg'}">${pts>=0?'+':''}${f(pts)}</td><td class="${r.pnl_usd>=0?'pos':'neg'}">${r.pnl_usd}</td><td>${r.reason.replace('Take-profit hit','Target hit')}</td></tr>`}).join('');
 $('hist-empty').style.display=S.history.length?'none':'block';
 const h=S.history[0];
 if(h&&h.id!==lastHistId){if(lastHistId!==null&&!firstLoad)toast('<b>Trade closed</b> ('+esc(h.side)+')<br>'+esc(h.reason.replace('Take-profit hit','Target hit'))+'<br><b class="'+(h.pnl_usd>=0?'pos':'neg')+'">'+(h.pnl_usd>=0?'+':'')+'$'+h.pnl_usd+'</b>',h.pnl_usd>=0?'good':'badt');lastHistId=h.id}
 else if(!h&&lastHistId===null)lastHistId=0;
 firstLoad=false;
}
async function tick(){try{render(await jget('/api/my/state'))}catch(e){}}

/* ---------- actions ---------- */
const KEYS=['side','size','entry','target','stop'];
function load(){try{const v=JSON.parse(localStorage.getItem('mytrade-form')||'{}');KEYS.forEach(k=>{if(v[k]!=null)$('f-'+k).value=v[k]})}catch(e){}}
function save(){const v={};KEYS.forEach(k=>v[k]=$('f-'+k).value);localStorage.setItem('mytrade-form',JSON.stringify(v))}
async function start(){
 $('f-err').textContent='';const b=$('f-go');b.disabled=true;
 try{const body={};KEYS.forEach(k=>body[k]=$('f-'+k).value);save();
  const S=await jpost('/api/my/open',body);toast('<b>Trade added</b><br>Tracking your '+S.trade.side+' @ '+f(S.trade.entry),'good');render(S);
 }catch(e){$('f-err').textContent=e.message}
 b.disabled=false;
}
$('f-go').onclick=start;
$('f-live').onclick=()=>{const p=livePrice||parseFloat($('price').textContent);if(p)$('f-entry').value=p.toFixed(2)};
KEYS.forEach(k=>$('f-'+k).addEventListener('keydown',e=>{if(e.key==='Enter')start()}));
$('closebtn').onclick=()=>{$('c-price').value=(livePrice||curTrade&&curTrade.last_price||'').toString().slice(0,10);$('c-err').textContent='';$('ov-close').classList.add('on');setTimeout(()=>$('c-price').focus(),100)};
$('c-no').onclick=()=>$('ov-close').classList.remove('on');
$('c-yes').onclick=async()=>{
 try{const S=await jpost('/api/my/close',{exit_price:$('c-price').value});$('ov-close').classList.remove('on');render(S)}
 catch(e){$('c-err').textContent=e.message}
};
$('logout').onclick=async()=>{await fetch('/api/logout',{method:'POST'});location.href='/login'};

/* ---------- start ---------- */
applyChartTheme();window.addEventListener('themechange',()=>{applyChartTheme();lineSig='';drawTrade(curTrade);SR.reset();SR.draw(cs,lastLv,SR.on())});
(async()=>{try{const me=await jget('/api/me');$('user').textContent=me.user;symLower=me.symbol.toLowerCase();$('sym').textContent=me.symbol}catch(e){return}
 load();connectWs();await tick();loadChart();
 setInterval(tick,1000);setInterval(loadChart,5000)})();
