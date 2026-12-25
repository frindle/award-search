import test from 'node:test';
import assert from 'node:assert/strict';
import { handleEmail, handleFetch } from './handlers.js';
import { pickCode } from './picker.js';

function kv() {
  const m = new Map();
  return { m, put: async (k, v, o) => m.set(k, { v, o }), get: async (k) => m.get(k)?.v ?? null, list: async () => ({ keys: [...m.keys()].map((name) => ({ name })) }) };
}
const mail = (from, body, ct = 'text/plain') => ({
  rawSize: body.length,
  raw: new Response(`From: Sender <${from}>\r\nTo: x@example.test\r\nContent-Type: ${ct}; charset=utf-8\r\n\r\n${body}`).body,
});
const env = (k) => ({ AWARD_CODES: k, PULL_TOKEN_SHA256: '1a7674eb4ee78df7e1ac439a93c3fa8e3c945784d4dec9fd8e3011738b2f1d62' /* sha256 of 'tok' */ });
const req = (tok) => new Request('https://x.test/codes', { headers: tok ? { authorization: 'Bearer ' + tok } : {} });

test('picker: real codes', () => {
  assert.equal(pickCode('Your verification code is 483920. It expires soon.'), '483920');
  assert.equal(pickCode('Use code: 7731 to sign in'), '7731');
  assert.equal(pickCode('483920 is your one-time code'), '483920');
});
test('picker: near-miss digits', () => {
  assert.equal(pickCode('Flight 1234 departs 2027. Call 555-0100. Booking ref 482910'), null);
  assert.equal(pickCode('Your code is valid for 2027 only, flight UA 1234'), null);
  assert.equal(pickCode('Your security code 12.50 miles'), null);
  assert.equal(pickCode('Confirmation number 482910'), null);
});
test('picker: skips flight number, takes code', () => {
  assert.equal(pickCode('Flight 4821 to Paris. Your verification code is 905512.'), '905512');
});
test('stores code for a program sender, nothing for others', async () => {
  const k = kv();
  await handleEmail(mail('no-reply@email.united.com', 'Your verification code is 483920'), env(k));
  await handleEmail(mail('x@evil.test', 'Your verification code is 111111'), env(k));
  assert.deepEqual([...k.m.keys()], ['code:united']);
  assert.equal(k.m.get('code:united').o.expirationTtl, 600);
  const stored = k.m.get('code:united').v;
  assert.ok(!/@|Sender|Your verification/.test(stored));
});
test('html and quoted-printable', async () => {
  const k = kv();
  await handleEmail(mail('a@delta.com', '<p>Your code is<b> 112233</b></p>=\r\n', 'text/html'), env(k));
  assert.ok(k.m.has('code:delta'));
});
test('confirmation link kept 24h, only provider hosts', async () => {
  const k = kv();
  await handleEmail(mail('forwarding-noreply@google.com', 'Confirm: https://mail.google.com/mail/vf-abc123 and https://evil.test/x'), env(k));
  const [[key, rec]] = [...k.m];
  assert.ok(key.startsWith('conf:'));
  assert.equal(rec.o.expirationTtl, 86400);
  assert.match(rec.v, /mail\.google\.com/);
  assert.ok(!/evil/.test(rec.v));
});
test('pull needs the token', async () => {
  const k = kv();
  await handleEmail(mail('a@delta.com', 'Your code is 112233'), env(k));
  assert.equal((await handleFetch(req(), env(k))).status, 401);
  assert.equal((await handleFetch(req('bad'), env(k))).status, 401);
  const r = await handleFetch(req('tok'), env(k));
  const j = await r.json();
  assert.deepEqual(j.codes.map((c) => [c.program, c.code]), [['delta', '112233']]);
  const later = await (await handleFetch(req('tok'), env(k), Date.now() + 700000)).json();
  assert.equal(later.codes.length, 0);
});
test('oversize mail dropped', async () => {
  const k = kv();
  const m = mail('a@delta.com', 'Your code is 112233'); m.rawSize = 9e9;
  await handleEmail(m, env(k));
  assert.equal(k.m.size, 0);
});
test('alias-forwarded mail counts as its original sender', async () => {
  const k = kv();
  const body = 'X-AnonAddy-Original-Sender: no-reply@united.com\r\n\r\nYour verification code is 483920';
  await handleEmail({ raw: new Response(`From: "United" <alias+no-reply=united.com@alias.example>\r\n${body}`).body }, env(k));
  assert.deepEqual([...k.m.keys()], ['code:united']);
});

import { pickBalance } from './balance.js';
test('balance: real wordings', () => {
  assert.equal(pickBalance('Your balance: 45,230 miles'), 45230);
  assert.equal(pickBalance('Current balance is 1,200 points as of today'), 1200);
  assert.equal(pickBalance('You have 88,000 miles available to use'), 88000);
  assert.equal(pickBalance('Previous balance 40,000 Points balance 45,230'), 45230);
});
test('balance: near misses', () => {
  assert.equal(pickBalance('You earned 5,000 bonus miles this month'), null);
  assert.equal(pickBalance('You need 20,000 more miles. Balance statement attached'), null);
  assert.equal(pickBalance('Your balance of 3,000 miles will expire on 12/31'), null);
  assert.equal(pickBalance('Earn up to 50,000 miles. Balance transfer fee $95'), null);
  assert.equal(pickBalance('Flight 1234, balance due $250'), null);
  assert.equal(pickBalance('Your balance: 12.50 points'), null);
  assert.equal(pickBalance('Account balance 12/24/2026'), null);
  assert.equal(pickBalance('Balance: 45 230 miles'), null);
  assert.equal(pickBalance('45 230 miles available'), null);
  assert.equal(pickBalance('45.230 miles available'), null);
  assert.equal(pickBalance('Award receipt. Total miles 25,000'), null);
});
test('balance stored, newest mail date wins, seen mark otherwise', async () => {
  const k = kv();
  const withDate = (d, body, from = 'a@delta.com') => ({ rawSize: 9, raw: new Response(`From: <${from}>\r\nDate: ${d}\r\nContent-Type: text/plain\r\n\r\n${body}`).body });
  await handleEmail(withDate('Mon, 14 Dec 2026 10:00:00 +0000', 'Your balance: 50,000 miles'), env(k));
  await handleEmail(withDate('Mon, 07 Dec 2026 10:00:00 +0000', 'Your balance: 10,000 miles'), env(k));
  assert.equal(JSON.parse(k.m.get('bal:delta').v).balance, 50000);
  assert.equal(k.m.get('bal:delta').o.expirationTtl, 35 * 86400);
  await handleEmail(withDate('Tue, 15 Dec 2026 10:00:00 +0000', 'Hello, summer sale'), env(k, 1), );
  const k2 = kv();
  await handleEmail(withDate('Tue, 15 Dec 2026 10:00:00 +0000', 'Summer sale, book now'), env(k2));
  assert.deepEqual([...k2.m.keys()], ['seen:delta']);
  assert.ok(!/sale/.test(k2.m.get('seen:delta').v));
  const j = await (await handleFetch(req('tok'), env(k), Date.now())).json();
  assert.equal(j.balances[0].balance, 50000);
  assert.equal(j.balances[0].mail_date, '2026-12-14');
  assert.ok(!('code' in j.balances[0]));
});
