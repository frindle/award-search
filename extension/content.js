// Isolated world: passes what page.js saw to the background, and shows the mailbox code next to a sign-in code box.
(function () {
  const program = programForHost(location.hostname);
  if (!program) return;
  const SEARCHY = /award|avail|search|flight|shop|fare|redeem|calendar|reward|offer|trip|rate|room/i;

  window.addEventListener('message', (e) => {
    if (e.source !== window || !e.data || e.data.awardSeen !== 1) return;
    const blocked = [403, 429, 503].includes(e.data.status);
    if (!blocked && !SEARCHY.test(e.data.url)) return;
    let json = null;
    if (!blocked) { try { json = JSON.parse(e.data.text); } catch (x) { return; } }
    chrome.runtime.sendMessage({ type: 'seen', program, status: e.data.status, path: new URL(e.data.url, location.href).pathname, json });
  });

  // Code panel: only after the user presses the button; fills the box only on click.
  const BOX = 'input[autocomplete="one-time-code"], input[name*="otp" i], input[id*="otp" i], input[name*="code" i], input[id*="code" i], input[placeholder*="code" i]';
  let shown = new WeakSet();
  function panel(input) {
    if (shown.has(input)) return;
    shown.add(input);
    const host = document.createElement('div');
    const root = host.attachShadow({ mode: 'closed' });
    const style = document.createElement('style');
    style.textContent = 'div{font:13px system-ui;margin:4px 0;padding:6px 8px;border:2px solid #0a47b0;border-radius:6px;background:#fff;color:#101828}button{font:inherit;margin-left:6px;padding:2px 8px}';
    const box = document.createElement('div');
    const msg = document.createElement('span');
    const wait = document.createElement('button');
    wait.textContent = 'Wait for a code';
    box.append(msg, wait);
    root.append(style, box);
    input.insertAdjacentElement('afterend', host);
    let timer = null;
    wait.addEventListener('click', () => {
      const end = Date.now() + 120000;
      msg.textContent = 'Waiting for a code from your mailbox. ';
      wait.disabled = true;
      const poll = () => chrome.runtime.sendMessage({ type: 'codes' }, (r) => {
        const c = r && r.ok && (r.codes || []).find((x) => x.program === program);
        if (c) {
          msg.textContent = 'Code ' + c.code + ', ' + c.age_s + ' s old. ';
          const fill = document.createElement('button');
          fill.textContent = 'Fill it in';
          fill.addEventListener('click', () => { input.value = c.code; input.dispatchEvent(new Event('input', { bubbles: true })); input.dispatchEvent(new Event('change', { bubbles: true })); });
          box.append(fill); wait.remove(); return;
        }
        if (r && r.enabled === false) { msg.textContent = 'Mailbox is not set up. Type the code by hand.'; wait.remove(); return; }
        if (Date.now() < end) timer = setTimeout(poll, 5000);
        else { msg.textContent = 'No code arrived in 2 minutes. '; wait.disabled = false; }
      });
      poll();
    });
  }
  const scan = () => document.querySelectorAll(BOX).forEach((i) => { if (i.type !== 'hidden' && i.offsetParent) panel(i); });
  new MutationObserver(scan).observe(document.documentElement, { childList: true, subtree: true });
  scan();
})();
