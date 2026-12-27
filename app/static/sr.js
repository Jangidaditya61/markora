/* Support & resistance helpers shared by the Dashboard and My Trade charts. Needs theme.js (Theme.cv). */
window.SR = (function () {
  var lines = [], sig = '';
  var dots = function (n) { return '\u25CF'.repeat(n) + '\u25CB'.repeat(3 - n); };
  var WORD = { 1: 'weak', 2: 'moderate', 3: 'strong' };
  function draw(series, lv) {
    var s = JSON.stringify(lv ? [lv.supports, lv.resistances] : null);
    if (s === sig) return;
    sig = s;
    lines.forEach(function (l) { try { series.removePriceLine(l); } catch (e) {} });
    lines = [];
    if (!lv) return;
    function add(arr, pre, col) {
      arr.slice(0, 3).forEach(function (l, i) {
        lines.push(series.createPriceLine({ price: l.price, color: col, lineStyle: 3, lineWidth: l.strength >= 3 ? 2 : 1,
          axisLabelVisible: true, title: pre + (i + 1) + ' ' + dots(l.strength) }));
      });
    }
    add(lv.resistances || [], 'R', Theme.cv('r'));
    add(lv.supports || [], 'S', Theme.cv('g'));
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
  return { draw: draw, html: html, reset: reset };
})();
