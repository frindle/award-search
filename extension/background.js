importScripts('lib.js', 'programs.js');
const day = () => new Date().toISOString().slice(0, 10);

async function cfg() {
  const c = await chrome.storage.local.get({ tool: '', token: '', on: {}, learn: {}, times: {}, blocks: {}, paused: {}, captures: {} });
  return c;
}
const authHeaders = (c) => ({ authorization: 'Bearer ' + c.token, 'content-type': 'application/json' });

async function toolPost(c, path, body) {
  const r = await fetch(c.tool.replace(/\/$/, '') + path, { method: 'POST', headers: authHeaders(c), body: JSON.stringify(body) });
  return r.status;
}

async function onSeen(m) {
  const c = await cfg();
  const p = PROGRAMS[m.program];
  if (!p || !c.tool || !c.token || !c.on[m.program]) return { ok: false, reason: 'off' };
  const now = Date.now();
  if (AwardLib.BLOCKS.includes(m.status)) {
    const b = AwardLib.onBlock(c.blocks[m.program] || [], now);
    c.blocks[m.program] = b.blocks; c.paused[m.program] = b.pausedUntil;
    await chrome.storage.local.set({ blocks: c.blocks, paused: c.paused });
    await toolPost(c, '/api/block', { program: m.program, status: m.status, reason: 'seen by the page' });
    return { ok: false, reason: 'blocked' };
  }
  const times = c.times[m.program] || [];
  const st = AwardLib.pace(p.tier, times, now, c.paused[m.program]);
  if (!st.ok) return { ok: false, reason: st.reason };
  const clean = AwardLib.sanitize(m.json);
  if (c.learn[m.program]) {
    const list = c.captures[m.program] || [];
    list.push({ at: new Date(now).toISOString(), path: m.path, body: clean });
    c.captures[m.program] = list.slice(-10);
  }
  const rows = AwardLib.findRows(clean, null);
  c.times[m.program] = times.filter((t) => now - t < 86400e3).concat(now);
  await chrome.storage.local.set({ times: c.times, captures: c.captures });
  if (!rows.length) return { ok: true, rows: 0 };
  const status = await toolPost(c, '/api/ingest', { program: m.program, kind: 'flight', rows, origin: 'extension' });
  return { ok: status === 200, rows: rows.length, status };
}

async function codes() {
  const c = await cfg();
  if (!c.tool || !c.token) return { ok: false, reason: 'not set up' };
  const r = await fetch(c.tool.replace(/\/$/, '') + '/api/codes', { headers: authHeaders(c) });
  if (!r.ok) return { ok: false, reason: 'tool said ' + r.status };
  return Object.assign({ ok: true }, await r.json());
}

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  if (sender.id !== chrome.runtime.id) return;
  if (m.type === 'seen') onSeen(m).then(reply);
  else if (m.type === 'codes') codes().then(reply);
  else return;
  return true;
});
