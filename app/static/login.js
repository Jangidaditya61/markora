const $=id=>document.getElementById(id), sleep=ms=>new Promise(r=>setTimeout(r,ms));
const CHECK='<svg width="16" height="16" viewBox="0 0 16 16"><path d="M3 8.5l3.2 3L13 4.5" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const CROSS='<svg width="16" height="16" viewBox="0 0 16 16"><path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>';
function mark(id,st){const el=$(id);el.className=st;el.firstElementChild.innerHTML=st==='run'?'<span class="spin"></span>':st==='ok'?CHECK:st==='bad'?CROSS:''}
$('eye').onclick=()=>{const p=$('p');p.type=p.type==='password'?'text':'password';$('eye').textContent=p.type==='password'?'show':'hide'};
// pre-fill the default local login (server only sends it while the password is still the default)
fetch('/api/login-hint').then(r=>r.json()).then(h=>{if(h.username){$('u').value=h.username;$('p').value=h.password}}).catch(()=>{});
fetch('/api/login-options').then(r=>r.json()).then(o=>{if(o.totp){$('codebox').style.display='block';$('c').required=true}}).catch(()=>{});
// live price teaser from Binance (public)
(async()=>{try{const r=await fetch('https://fapi.binance.com/fapi/v1/ticker/price?symbol=ETHUSDC');const j=await r.json();$('tk').textContent='ETHUSDC '+Number(j.price).toFixed(2)}catch(e){$('tk').textContent='ETHUSDC'}})();
function fail(msg){const e=$('err');e.textContent=msg;e.style.display='block';const c=$('card');c.classList.remove('shake');void c.offsetWidth;c.classList.add('shake')}
$('card').onsubmit=async ev=>{
 ev.preventDefault();$('err').style.display='none';
 const go=$('go');go.disabled=true;go.textContent='Signing in...';
 $('steps').style.display='block';['s1','s2','s3','s4'].forEach(i=>mark(i,''));$('bar').style.width='0';
 mark('s1','run');
 let res;
 try{res=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:$('u').value.trim(),password:$('p').value,code:$('c').value})})}
 catch(e){mark('s1','bad');fail('Cannot reach the server.');go.disabled=false;go.textContent='Sign in';return}
 if(!res.ok){mark('s1','bad');const j=await res.json().catch(()=>({}));fail(j.detail||'Sign in failed');go.disabled=false;go.textContent='Sign in';return}
 mark('s1','ok');$('bar').style.width='25%';await sleep(250);
 mark('s2','run');await sleep(450);mark('s2','ok');$('bar').style.width='50%';
 mark('s3','run');
 let st=null;for(let i=0;i<10&&!(st&&st.price);i++){try{st=await (await fetch('/api/state')).json()}catch(e){}if(!(st&&st.price))await sleep(500)}
 if(st&&st.price){mark('s3','ok')}else{mark('s3','bad')}
 $('bar').style.width='80%';mark('s4','run');await fetch('/api/trade').catch(()=>{});await sleep(350);mark('s4','ok');
 $('bar').style.width='100%';go.textContent='Welcome';await sleep(450);location.href='/';
};
