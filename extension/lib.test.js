const test = require('node:test');
const assert = require('node:assert');
const L = require('./lib.js');
const { programForHost, PROGRAMS } = require('./programs.js');

test('sanitize drops identity, session and balance fields and odd values', () => {
  const o = L.sanitize({ date: '2027-03-10', miles: 85000, memberNumber: '123456789', accessToken: 'abc', balance: 5000,
    firstName: 'A', nested: { Cookie: 'x', email: 'a@b.co', note: 'mail me at a@b.co', ok: 1 }, ref: '123456789012', list: [{ sessionId: 'z', miles: 1 }] });
  assert.deepEqual(o, { date: '2027-03-10', miles: 85000, nested: { note: '[removed]', ok: 1 }, ref: '[removed]', list: [{ miles: 1 }] });
});

test('findRows reads date plus miles, filters by day', () => {
  const j = { data: { offers: [{ date: '2027-03-10', miles: 70000, taxes: 55.1, seatsLeft: 3, carrier: 'AS' }, { date: '2027-03-11', miles: 60000 }, { date: '2027-03-10' }] } };
  assert.deepEqual(L.findRows(j, '2027-03-10'), [{ date: '2027-03-10', miles: 70000, taxes: 55.1, seats: 3, airlines: ['AS'], direct: false }]);
  assert.equal(L.findRows(j, null).length, 2);
});

test('pace: gap, hour, day limits per tier', () => {
  const now = 1e10;
  assert.equal(L.pace('public', [], now).ok, true);
  assert.equal(L.pace('public', [now - 5000], now).ok, false);
  assert.equal(L.pace('signin', [now - 20000], now).ok, false);
  assert.equal(L.pace('signin', [now - 31000], now).ok, true);
  const ten = Array.from({ length: 10 }, (_, i) => now - 40000 - i * 60000);
  assert.equal(L.pace('signin', ten, now).reason, 'hourly limit reached');
  const day = Array.from({ length: 30 }, (_, i) => now - 4000000 - i * 2000000);
  assert.equal(L.pace('signin', day, now).reason, 'daily limit reached');
});

test('block pauses 15 minutes, second block stops for the day', () => {
  const now = 1e10;
  const a = L.onBlock([], now);
  assert.equal(a.pausedUntil - now, 900e3);
  const b = L.onBlock(a.blocks, now + 1000e3);
  assert.equal(b.pausedUntil - (now + 1000e3), 86400e3);
  assert.equal(L.pace('public', [], now + 5000, a.pausedUntil).ok, false);
});

test('hosts map to programs', () => {
  assert.equal(programForHost('www.ihg.com'), 'ihg');
  assert.equal(programForHost('delta.com'), null);
  assert.ok(Object.keys(PROGRAMS).length === 14);
});

test('sanitize drops 9+ digit runs even inside a word, emails and tokens', () => {
  const o = L.sanitize({ a: 'ref AB1234567890', b: 'x@y.com', c: 'ok 12345678', d: { cookie: 'z' } });
  assert.deepEqual(o, { a: '[removed]', b: '[removed]', c: 'ok 12345678', d: {} });
});
