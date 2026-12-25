// Pure helpers shared by the background worker and the tests. No network, no DOM.
(function (root) {
  const LIMITS = { public: { gap: 10, hour: 20, day: 60 }, signin: { gap: 30, hour: 10, day: 30 }, hotel: { gap: 15, hour: 30, day: 100 } };
  const BLOCKS = [403, 429, 503];
  // Keys that can hold identity, money or session data. Their values are dropped before anything is written.
  const SECRET_KEY = /cookie|token|auth|session|secret|password|passw|pin$|email|mail|phone|mobile|name$|firstname|lastname|surname|member|account|loyalty|ffn|frequent|number$|balance|points?balance|milesbalance|tier|address|passport|birth|dob|card|csrf|xsrf|jwt|bearer|userid|user_id|customer/i;
  const SECRET_VAL = /[\w.+-]+@[\w-]+\.[\w.]+|\beyJ[\w-]{10,}\.[\w-]{10,}|\b\d{9,}\b/;

  function sanitize(v, depth) {
    depth = depth || 0;
    if (depth > 12) return null;
    if (Array.isArray(v)) return v.slice(0, 500).map((x) => sanitize(x, depth + 1));
    if (v && typeof v === 'object') {
      const o = {};
      for (const k of Object.keys(v)) { if (!SECRET_KEY.test(k)) o[k] = sanitize(v[k], depth + 1); }
      return o;
    }
    if (typeof v === 'string') return SECRET_VAL.test(v) ? '[removed]' : v.slice(0, 200);
    return v;
  }

  const isDate = (s) => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}/.test(s);
  function* walk(o) {
    if (Array.isArray(o)) { for (const x of o) yield* walk(x); }
    else if (o && typeof o === 'object') { yield o; for (const k of Object.keys(o)) yield* walk(o[k]); }
  }
  const pick = (n, keys, type) => { for (const k of keys) if (typeof n[k] === type) return n[k]; };

  // Generic reader: any object with a date and a positive mileage is a row. Unproven until a real capture passes.
  function findRows(json, day) {
    const rows = [];
    for (const n of walk(json)) {
      const d = pick(n, ['date', 'departureDate', 'day', 'flightDate'], 'string');
      const miles = pick(n, ['miles', 'points', 'mileage', 'pointsRequired', 'awardMiles', 'milesRequired'], 'number');
      if (!isDate(d) || !(miles > 0)) continue;
      if (day && d.slice(0, 10) !== day) continue;
      const taxes = pick(n, ['taxes', 'tax', 'taxesAndFees', 'cash'], 'number');
      const seats = pick(n, ['seats', 'seatsLeft', 'seatsAvailable', 'remainingSeats'], 'number');
      const al = pick(n, ['airline', 'carrier', 'marketingCarrier'], 'string');
      rows.push({ date: d.slice(0, 10), miles: Math.round(miles), taxes: taxes === undefined ? null : taxes, seats: seats || null,
                  airlines: al ? [al.slice(0, 3)] : [], direct: n.stops === 0 || n.nonstop === true });
    }
    return rows.slice(0, 100);
  }

  // Pace in code: gap, per hour, per day. times = ms timestamps of earlier reads. Returns {ok, wait_s, reason}.
  function pace(tier, times, now, pausedUntil) {
    const L = LIMITS[tier];
    if (pausedUntil && now < pausedUntil) return { ok: false, wait_s: Math.ceil((pausedUntil - now) / 1000), reason: 'paused after a block' };
    const last = times.length ? Math.max(...times) : 0;
    if (now - last < L.gap * 1000) return { ok: false, wait_s: Math.ceil((L.gap * 1000 - (now - last)) / 1000), reason: 'too soon after the last read' };
    if (times.filter((t) => now - t < 3600e3).length >= L.hour) return { ok: false, wait_s: 600, reason: 'hourly limit reached' };
    if (times.filter((t) => now - t < 86400e3).length >= L.day) return { ok: false, wait_s: 3600, reason: 'daily limit reached' };
    return { ok: true, wait_s: 0, reason: '' };
  }

  // A 403, 429 or 503 pauses a program 15 minutes; a second one the same day stops it until tomorrow.
  function onBlock(blocks, now) {
    const recent = blocks.filter((t) => now - t < 86400e3);
    recent.push(now);
    return { blocks: recent, pausedUntil: now + (recent.length >= 2 ? 86400e3 : 900e3) };
  }

  root.AwardLib = { LIMITS, BLOCKS, sanitize, findRows, pace, onBlock };
  if (typeof module !== 'undefined') module.exports = root.AwardLib;
})(typeof self !== 'undefined' ? self : globalThis);
