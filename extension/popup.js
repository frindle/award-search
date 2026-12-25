const $ = (id) => document.getElementById(id);
async function draw() {
  const c = await chrome.storage.local.get({ tool: '', token: '', on: {}, learn: {}, times: {}, paused: {} });
  $('tool').value = c.tool; $('token').value = c.token ? '********' : '';
  const t = $('t'); t.textContent = '';
  const now = Date.now();
  for (const [id, p] of Object.entries(PROGRAMS)) {
    const used = (c.times[id] || []).filter((x) => now - x < 86400e3).length;
    const limit = AwardLib.LIMITS[p.tier].day;
    const tr = t.insertRow();
    const cb = (key, on) => { const i = document.createElement('input'); i.type = 'checkbox'; i.checked = !!on; i.addEventListener('change', async () => { const s = await chrome.storage.local.get({ [key]: {} }); s[key][id] = i.checked; await chrome.storage.local.set(s); }); return i; };
    tr.insertCell().textContent = id;
    const c1 = tr.insertCell(); c1.append(cb('on', c.on[id]), ' read');
    const c2 = tr.insertCell(); c2.append(cb('learn', c.learn[id]), ' learn');
    tr.insertCell().textContent = used + '/' + limit + (c.paused[id] > now ? ' paused' : '');
  }
}
$('save').addEventListener('click', async () => {
  const tool = $('tool').value.trim();
  try { const u = new URL(tool); if (!['http:', 'https:'].includes(u.protocol)) throw 0;
    const ok = await chrome.permissions.request({ origins: [u.origin + '/*'] });
    if (!ok) { $('msg').textContent = 'Permission for that address was refused.'; return; }
  } catch (e) { $('msg').textContent = 'Enter an address like http://host:port'; return; }
  const set = { tool }; const tok = $('token').value; if (tok && tok !== '********') set.token = tok;
  await chrome.storage.local.set(set); $('msg').textContent = 'Saved.'; draw();
});
$('dl').addEventListener('click', async () => {
  const { captures } = await chrome.storage.local.get({ captures: {} });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(captures, null, 1)], { type: 'application/json' }));
  a.download = 'award-learn-captures.json'; a.click();
});
draw();
