importScripts('lib.js', 'programs.js', 'parsers.js');
const SEARCHY = /award|avail|search|flight|shop|fare|redeem|calendar|reward|offer|trip|rate|room/i;

const cfg = () => chrome.storage.local.get({ tool: '', token: '', on: {}, learn: {}, times: {}, blocks: {}, paused: {}, captures: {} });
const authHeaders = (c) => ({ authorization: 'Bearer ' + c.token, 'content-type': 'application/json' });

async function toolPost(c, path, body) {
  try {
    const r = await fetch(c.tool.replace(/\/$/, '') + path, { method: 'POST', headers: authHeaders(c), body: JSON.stringify(body) });
    return r.status;
  } catch (e) { return 0; }
}

// Pace gates opening a page, once per page load. What a loaded page already received is read without further limits.
async function onLoad(m) {
  const c = await cfg();
  const p = PROGRAMS[m.program];
  if (!p || !c.tool || !c.token || !c.on[m.program]) return { allow: false, reason: 'off' };
  const now = Date.now();
  const times = c.times[m.program] || [];
  const st = AwardLib.pace(p.tier, times, now, c.paused[m.program]);
  if (!st.ok) return { allow: false, reason: st.reason };
  c.times[m.program] = times.filter((t) => now - t < 86400e3).concat(now);
  await chrome.storage.local.set({ times: c.times });
  await toolPost(c, '/api/visit', { program: m.program });
  return { allow: true };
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
  if (c.paused[m.program] > now) return { ok: false, reason: 'paused' };
  const parsed = AwardParsers.parseFor(m.program, m.path, m.json, { url: m.url, page: m.page });
  if (c.learn[m.program] && (parsed || SEARCHY.test(m.path))) {
    const list = c.captures[m.program] || [];
    list.push({ at: new Date(now).toISOString(), path: m.path, guess_rows: AwardLib.findRows(AwardLib.sanitize(m.json), null).length, body: AwardLib.sanitize(m.json) });
    c.captures[m.program] = list.slice(-10);
    await chrome.storage.local.set({ captures: c.captures });
  }
  if (parsed && Number.isInteger(parsed.balance)) await toolPost(c, '/api/balance', { program: m.program, amount: parsed.balance }); // program + number only
  if (!parsed || !parsed.rows || !parsed.rows.length) return { ok: true, rows: 0 };
  const status = await toolPost(c, '/api/ingest', { program: m.program, kind: parsed.kind, parser: m.program, rows: parsed.rows });
  return { ok: status === 200, rows: parsed.rows.length, status };
}

async function codes() {
  const c = await cfg();
  if (!c.tool || !c.token) return { ok: false, reason: 'not set up' };
  try {
    const r = await fetch(c.tool.replace(/\/$/, '') + '/api/codes', { headers: authHeaders(c) });
    if (!r.ok) return { ok: false, reason: 'tool said ' + r.status };
    return Object.assign({ ok: true }, await r.json());
  } catch (e) { return { ok: false, reason: 'tool unreachable' }; }
}

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  if (sender.id !== chrome.runtime.id) return;
  if (m.type === 'load') onLoad(m).then(reply);
  else if (m.type === 'seen') onSeen(m).then(reply);
  else if (m.type === 'codes') codes().then(reply);
  else return;
  return true;
});
