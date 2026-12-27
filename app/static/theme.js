/* Theme engine shared by the login, dashboard and My Trade pages.
   Themes are CSS variable sets applied via <html data-theme="...">. The choice is saved in localStorage. */
(function () {
  var THEMES = {
    dark: { label: 'Dark', scheme: 'dark', sw: ['#070a12', '#38bdf8'], v: {
      bg: '#070a12', p1: '#0e1422', p2: '#141b2d', bd: '#ffffff12', tx: '#e8ecf3', mu: '#8b95a7',
      g: '#22c55e', r: '#ef4444', y: '#eab308', ac: '#38bdf8', ac2: '#818cf8',
      o1: '#ffffff08', o2: '#ffffff0d', o3: '#ffffff14', o4: '#ffffff1f', inp: '#0b1020',
      topbg: '#0a0f1ccc', onac: '#04121f', scrim: '#030610b3', grid: '#ffffff0a', glow: '#1b2a4a55',
      card: 'rgba(20,26,40,.75)', shadow: '#0008' } },
    light: { label: 'Light', scheme: 'light', sw: ['#f3f5f9', '#0284c7'], v: {
      bg: '#f1f4f9', p1: '#ffffff', p2: '#ffffff', bd: '#0f172a1f', tx: '#0f172a', mu: '#4b5568',
      g: '#116b33', r: '#c81e1e', y: '#8a5206', ac: '#075985', ac2: '#4f46e5',
      o1: '#0f172a08', o2: '#0f172a0f', o3: '#0f172a14', o4: '#0f172a26', inp: '#eef2f8',
      topbg: '#ffffffe6', onac: '#ffffff', scrim: '#0f172a73', grid: '#0f172a14', glow: '#bcd0f066',
      card: 'rgba(255,255,255,.92)', shadow: '#0f172a33' } },
    midnight: { label: 'Midnight', scheme: 'dark', sw: ['#0b0820', '#a78bfa'], v: {
      bg: '#0b0820', p1: '#14103a', p2: '#1b1650', bd: '#ffffff17', tx: '#ece9ff', mu: '#9d98cf',
      g: '#34d399', r: '#fb7185', y: '#fbbf24', ac: '#a78bfa', ac2: '#f472b6',
      o1: '#ffffff08', o2: '#ffffff0f', o3: '#ffffff17', o4: '#ffffff24', inp: '#0d0a28',
      topbg: '#0e0a2ed9', onac: '#14103a', scrim: '#050310b3', grid: '#ffffff0d', glow: '#6d28d940',
      card: 'rgba(27,22,80,.75)', shadow: '#0009' } },
    terminal: { label: 'Terminal', scheme: 'dark', sw: ['#030a05', '#22c55e'], v: {
      bg: '#030a05', p1: '#06120a', p2: '#0a1a0f', bd: '#22c55e33', tx: '#c9f7d6', mu: '#6fae82',
      g: '#4ade80', r: '#f87171', y: '#facc15', ac: '#22c55e', ac2: '#84cc16',
      o1: '#22c55e0d', o2: '#22c55e14', o3: '#22c55e1f', o4: '#22c55e33', inp: '#04100a',
      topbg: '#040e07e6', onac: '#02100a', scrim: '#000000b3', grid: '#22c55e14', glow: '#16a34a26',
      card: 'rgba(8,24,14,.8)', shadow: '#000a' } }
  };
  var ORDER = ['auto', 'dark', 'light', 'midnight', 'terminal'];
  var KEY = 'theme';

  function css() {
    var out = '';
    Object.keys(THEMES).forEach(function (n) {
      var t = THEMES[n], parts = [];
      Object.keys(t.v).forEach(function (k) { parts.push('--' + k + ':' + t.v[k]); });
      out += 'html[data-theme="' + n + '"]{' + parts.join(';') + ';color-scheme:' + t.scheme + '}';
    });
    out += '.tsw{position:relative;display:inline-block}' +
      '.tsw-btn{display:inline-flex;align-items:center;gap:8px;background:var(--o2);border:1px solid var(--bd);color:var(--tx);padding:7px 12px;border-radius:10px;font:inherit;cursor:pointer}' +
      '.tsw-btn:hover{background:var(--o3)}' +
      '.tsw-dot{width:14px;height:14px;border-radius:50%;border:1px solid var(--bd);background:linear-gradient(135deg,var(--bg) 50%,var(--ac) 50%)}' +
      '.tsw-menu{display:none;position:absolute;right:0;top:calc(100% + 6px);z-index:200;min-width:190px;padding:6px;border-radius:14px;background:var(--p2);border:1px solid var(--bd);box-shadow:0 18px 50px var(--shadow)}' +
      '.tsw.open .tsw-menu{display:block}' +
      '.tsw-item{display:flex;align-items:center;gap:10px;width:100%;text-align:left;background:none;border:0;color:var(--tx);padding:9px 10px;border-radius:9px;font:inherit;cursor:pointer}' +
      '.tsw-item:hover{background:var(--o3)}.tsw-item.on{background:var(--o3);font-weight:700}' +
      '.tsw-sw{width:20px;height:20px;border-radius:50%;border:1px solid var(--bd);flex:none}' +
      '.tsw-tick{margin-left:auto;color:var(--ac);font-weight:800}';
    return out;
  }
  var st = document.createElement('style'); st.id = 'theme-vars'; st.textContent = css();
  document.head.appendChild(st);

  var mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: light)') : null;
  function pref() { var p = null; try { p = localStorage.getItem(KEY); } catch (e) {} return ORDER.indexOf(p) >= 0 ? p : 'auto'; }
  function resolve(p) { return p === 'auto' ? (mq && mq.matches ? 'light' : 'dark') : p; }

  function apply(p, save) {
    if (ORDER.indexOf(p) < 0) p = 'auto';
    if (save !== false) { try { localStorage.setItem(KEY, p); } catch (e) {} }
    var r = resolve(p);
    document.documentElement.setAttribute('data-theme', r);
    document.documentElement.setAttribute('data-theme-pref', p);
    markActive(p);
    window.dispatchEvent(new CustomEvent('themechange', { detail: r }));
  }
  function label(p) { return p === 'auto' ? 'Auto (system)' : THEMES[p].label; }
  function swatch(p) {
    if (p === 'auto') return 'linear-gradient(135deg,#070a12 50%,#f1f4f9 50%)';
    return 'linear-gradient(135deg,' + THEMES[p].sw[0] + ' 50%,' + THEMES[p].sw[1] + ' 50%)';
  }
  function markActive(p) {
    document.querySelectorAll('.tsw-item').forEach(function (b) {
      var on = b.getAttribute('data-theme') === p;
      b.classList.toggle('on', on); b.querySelector('.tsw-tick').textContent = on ? '\u2713' : '';
    });
    document.querySelectorAll('.tsw-label').forEach(function (l) { l.textContent = label(p); });
  }
  function mount() {
    document.querySelectorAll('#themeSwitch').forEach(function (host) {
      host.className = (host.className + ' tsw').trim();
      host.innerHTML = '<button type="button" class="tsw-btn" aria-haspopup="true" aria-expanded="false" title="Change theme">' +
        '<span class="tsw-dot"></span><span class="tsw-label">Theme</span></button><div class="tsw-menu" role="menu">' +
        ORDER.map(function (p) {
          return '<button type="button" class="tsw-item" role="menuitem" data-theme="' + p + '"><span class="tsw-sw" style="background:' + swatch(p) +
            '"></span><span>' + label(p) + '</span><span class="tsw-tick"></span></button>';
        }).join('') + '</div>';
      var btn = host.querySelector('.tsw-btn');
      btn.addEventListener('click', function (e) {
        e.stopPropagation(); var o = host.classList.toggle('open'); btn.setAttribute('aria-expanded', o);
      });
      host.querySelectorAll('.tsw-item').forEach(function (it) {
        it.addEventListener('click', function () { apply(it.getAttribute('data-theme')); host.classList.remove('open'); btn.setAttribute('aria-expanded', 'false'); });
      });
    });
    markActive(pref());
  }
  document.addEventListener('click', function () { document.querySelectorAll('.tsw.open').forEach(function (h) { h.classList.remove('open'); }); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') document.querySelectorAll('.tsw.open').forEach(function (h) { h.classList.remove('open'); }); });
  window.addEventListener('storage', function (e) { if (e.key === KEY) apply(pref(), false); });  // other tab changed it
  if (mq) (mq.addEventListener ? mq.addEventListener('change', function () { if (pref() === 'auto') apply('auto', false); }) : 0);

  apply(pref(), false);  // set immediately (script runs in <head>) so there is no flash of the wrong theme
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount();

  window.Theme = {
    set: function (p) { apply(p); }, get: pref, resolved: function () { return resolve(pref()); },
    cv: function (n) { return getComputedStyle(document.documentElement).getPropertyValue('--' + n).trim(); },
    names: ORDER.slice()
  };
})();


/* Escape any server/third-party text before it goes into innerHTML; links must be http(s). */
window.esc = function (x) {
  return String(x == null ? '' : x).replace(/[&<>"']/g, function (c) {
    return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
  });
};
window.safeUrl = function (u) {
  return /^https?:\/\//i.test(String(u || '')) ? String(u) : '#';
};
