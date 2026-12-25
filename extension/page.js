// Runs inside the page (MAIN world). It only watches answers the page already receives; it sends no requests of its own.
(function () {
  const post = (url, status, text) => {
    const blocked = status === 403 || status === 429 || status === 503;
    if (!blocked && (typeof text !== 'string' || text.length > 2e6 || (text[0] !== '{' && text[0] !== '['))) return;
    window.postMessage({ awardSeen: 1, url: String(url).slice(0, 400), status, text: blocked ? '' : text }, location.origin);
  };
  const f = window.fetch;
  window.fetch = function () {
    const p = f.apply(this, arguments);
    p.then((r) => { const c = r.clone(); c.text().then((t) => post(r.url, r.status, t)).catch(() => {}); }).catch(() => {});
    return p;
  };
  const open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (m, u) {
    this.addEventListener('load', () => { try { if (this.responseType === '' || this.responseType === 'text') post(this.responseURL || u, this.status, this.responseText); } catch (e) {} });
    return open.apply(this, arguments);
  };
})();
