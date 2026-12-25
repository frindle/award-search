import { parseMail } from './mime.js';
import { pickCode, pickLink } from './picker.js';
import { pickBalance } from './balance.js';
import { programForDomain, isConfirmDomain } from './senders.js';

export const MAX_RAW_BYTES = 262144;
export const CODE_TTL = 600;      // 10 minutes
export const CONFIRM_TTL = 86400; // 24 hours
export const BAL_TTL = 35 * 86400; // balances and 'seen' marks

async function readCapped(stream, max) {
  const chunks = []; let n = 0;
  const r = stream.getReader();
  for (;;) {
    const { done, value } = await r.read();
    if (done) break;
    n += value.length;
    if (n > max) { await r.cancel(); return null; }
    chunks.push(value);
  }
  const all = new Uint8Array(n); let o = 0;
  for (const c of chunks) { all.set(c, o); o += c.length; }
  return new TextDecoder('latin1').decode(all); // bytes preserved; mime.js decodes charsets
}

// Nothing from the message body, address or code is ever logged.
export async function handleEmail(message, env) {
  if (typeof message.rawSize === 'number' && message.rawSize > MAX_RAW_BYTES) return;
  const raw = await readCapped(message.raw, MAX_RAW_BYTES);
  if (raw === null) return;
  const { fromHost, text, sentMs } = parseMail(raw);
  const now = Date.now();
  const program = programForDomain(fromHost);
  if (program) {
    const code = pickCode(text);
    const bal = pickBalance(text);
    if (code) await env.AWARD_CODES.put('code:' + program, JSON.stringify({ code, t: now }), { expirationTtl: CODE_TTL });
    if (bal !== null) {
      const d = Math.min(sentMs ?? now, now); // newest mail date wins; a future date counts as now
      const prev = JSON.parse((await env.AWARD_CODES.get('bal:' + program)) || 'null');
      if (!prev || d >= prev.d) await env.AWARD_CODES.put('bal:' + program, JSON.stringify({ balance: bal, d, t: now }), { expirationTtl: BAL_TTL });
    }
    if (!code && bal === null) await env.AWARD_CODES.put('seen:' + program, JSON.stringify({ t: now }), { expirationTtl: BAL_TTL });
    return;
  }
  if (isConfirmDomain(fromHost)) {
    const link = pickLink(text, (h) => isConfirmDomain(h));
    if (link) await env.AWARD_CODES.put('conf:' + now, JSON.stringify({ link, t: now }), { expirationTtl: CONFIRM_TTL });
  }
  // any other sender: dropped
}

// The Worker only holds the token's SHA-256 (hex), so nothing on Cloudflare can be used to pull.
async function tokenOk(given, wantHex) {
  if (!wantHex || !given) return false;
  const got = [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(given)))].map((x) => x.toString(16).padStart(2, '0')).join('');
  if (got.length !== wantHex.length) return false;
  let d = 0;
  for (let i = 0; i < got.length; i++) d |= got.charCodeAt(i) ^ wantHex.charCodeAt(i);
  return d === 0;
}

const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } });

export async function handleFetch(request, env, now = Date.now()) {
  const url = new URL(request.url);
  if (url.pathname !== '/codes' || request.method !== 'GET') return json({ error: 'not found' }, 404);
  const auth = (request.headers.get('authorization') || '').replace(/^Bearer /, '');
  if (!(await tokenOk(auth, env.PULL_TOKEN_SHA256))) return json({ error: 'unauthorized' }, 401);
  const out = { codes: [], confirmations: [], balances: [], seen: [] };
  const { keys } = await env.AWARD_CODES.list({ limit: 100 });
  for (const { name } of keys) {
    const rec = JSON.parse((await env.AWARD_CODES.get(name)) || 'null');
    if (!rec) continue;
    const age = Math.round((now - rec.t) / 1000);
    if (name.startsWith('code:') && age <= CODE_TTL) out.codes.push({ program: name.slice(5), code: rec.code, age_s: age });
    else if (name.startsWith('bal:')) out.balances.push({ program: name.slice(4), balance: rec.balance, mail_date: new Date(rec.d).toISOString().slice(0, 10), age_s: age });
    else if (name.startsWith('seen:')) out.seen.push({ program: name.slice(5), age_s: age });
    else if (name.startsWith('conf:') && age <= CONFIRM_TTL) out.confirmations.push({ link: rec.link, age_s: age });
  }
  return json(out);
}
