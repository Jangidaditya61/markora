/* Support & resistance helpers shared by the Dashboard and My Trade charts. Needs theme.js (Theme.cv). */
window.SR = (function () {
  var lines = [], sig = '';
  var dots = function (n) { return '\u25CF'.repeat(n) + '\u25CB'.repeat(3 - n); };
  var WORD = { 1: 'weak', 2: 'moderate', 3: 'strong' };
  var KEY = 'markora.sr';
  function on() { try { return localStorage.getItem(KEY) === '1'; } catch (e) { return false; } }
  function set(v) { try { localStorage.setItem(KEY, v ? '1' : '0'); } catch (e) {} }
  /* Wire a checkbox to the saved on/off choice; cb(on) runs on every change, also from another open tab. */
  function bind(box, cb) {
    box.checked = on();
    box.addEventListener('change', function () { set(box.checked); cb(box.checked); });
    window.addEventListener('storage', function (e) { if (e.key === KEY) { box.checked = on(); cb(on()); } });
  }
  function clear(series) { lines.forEach(function (l) { try { series.removePriceLine(l); } catch (e) {} }); lines = []; }
  /* show=false removes every line. show=true draws the nearest 3 supports/resistances and the two level-based stops. */
  function draw(series, lv, show) {
    var s = JSON.stringify(show && lv ? [lv.supports, lv.resistances, lv.setups] : null);
    if (s === sig) return;
    sig = s;
    clear(series);
    if (!show || !lv) return;
    function add(arr, pre, col, tag) {
      arr.slice(0, 3).forEach(function (l, i) {
        lines.push(series.createPriceLine({ price: l.price, color: col, lineStyle: 3, lineWidth: l.strength >= 3 ? 2 : 1,
          axisLabelVisible: true, title: pre + (i + 1) + (i === 0 && tag ? ' ' + tag : '') + ' ' + dots(l.strength) }));
      });
    }
    var st = lv.setups || {};
    add(lv.resistances || [], 'R', Theme.cv('r'), st.sell ? 'SELL' : '');
    add(lv.supports || [], 'S', Theme.cv('g'), st.buy ? 'BUY' : '');
    [['buy', 'BUY STOP'], ['sell', 'SELL STOP']].forEach(function (k) {
      if (st[k[0]]) lines.push(series.createPriceLine({ price: st[k[0]].stop, color: Theme.cv('y') || '#f59e0b', lineStyle: 2, lineWidth: 1,
        axisLabelVisible: true, title: k[1] }));
    });
  }
  function reset() { sig = ''; }
  function row(l, pre, i, cls) {
    return '<div class="srrow ' + cls + '"><span class="srtag">' + pre + (i + 1) + '</span><b>' + l.price.toFixed(2) + '</b>' +
      '<span class="srd">' + (l.dist > 0 ? '+' : '') + l.dist.toFixed(2) + ' pts</span>' +
      '<span class="srs" title="' + WORD[l.strength] + ', ' + l.touches + ' touches">' + dots(l.strength) + '</span>' +
      '<span class="srk">' + (l.kind === 'swing' ? l.touches + (l.touches === 1 ? ' touch' : ' touches') : l.kind) + '</span></div>';
  }
  function html(lv, price) {
    if (!lv || (!lv.supports.length && !lv.resistances.length)) return '<div class="placeholder">No levels found yet.</div>';
    var r = lv.resistances.map(function (l, i) { return row(l, 'R', i, 'res'); }).reverse().join('');
    var s = lv.supports.map(function (l, i) { return row(l, 'S', i, 'sup'); }).join('');
    return r + '<div class="srnow"><span>Price now</span><b>' + (price != null ? price.toFixed(2) : '--') + '</b></div>' + s;
  }
  function setupsHtml(st) {
    if (!st || (!st.buy && !st.sell)) return '';
    function card(x, cls) {
      if (!x) return '';
      var away = x.away, side = x.side;
      var where = Math.abs(away) < 0.005 ? 'at the level now' : (side === 'BUY' ? (away < 0 ? Math.abs(away).toFixed(2) + ' pts below price' : Math.abs(away).toFixed(2) + ' pts above price')
                                                                                 : (away > 0 ? Math.abs(away).toFixed(2) + ' pts above price' : Math.abs(away).toFixed(2) + ' pts below price'));
      return '<div class="srsetup ' + cls + '"><div class="srsh"><b>' + side + '</b><span>entry ' + where + '</span><em>R:R ' + x.rr.toFixed(2) + '</em></div>' +
        '<div class="srsg"><span>Entry<b>' + x.entry.toFixed(2) + '</b></span><span>Stop<b>' + x.stop.toFixed(2) + '</b></span><span>Target<b>' + x.target.toFixed(2) + '</b></span></div></div>';
    }
    return '<div class="srsetups">' + card(st.buy, 'buy') + card(st.sell, 'sell') +
      '<div class="hl">Level-based ideas: wait for price to reach the entry. They are not confidence-gated and have not been back-tested.</div></div>';
  }
  return { draw: draw, html: html, reset: reset, on: on, bind: bind, setupsHtml: setupsHtml,
           titles: function () { return lines.map(function (l) { return l.options().title; }); } };
})();
