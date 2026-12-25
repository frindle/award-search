// Picks a one-time code from message text, or null. Only a number near a code word counts.
const KEY = /(?:verification|security|one[- ]?time|login|sign[- ]?in|access|authentication|confirmation|passcode|pass code|otp|code)/i;
const BAD_BEFORE = /(?:flight|fl|booking|reservation|pnr|ticket|order|ref(?:erence)?|phone|tel|call|fax|invoice|account|member|number|no\.?|#|\+|\$|€|£)\s*(?:[A-Z]{1,3}\s*)?[:#.]?\s*$/i;

export function pickCode(text) {
  const t = text.replace(/\s+/g, ' ');
  const re = /\d{4,8}/g;
  let m;
  while ((m = re.exec(t))) {
    const s = m.index, e = s + m[0].length, c = m[0];
    const pre = t.slice(Math.max(0, s - 60), s), post = t.slice(e, e + 40);
    const prev = t[s - 1];
    if (prev && !/[\s:(">']/.test(prev)) continue; // glued to other characters
    if (/^[\w\-/%]/.test(post) || /^[.,]\d/.test(post)) continue; // 12345-678, 1234/5, 12.50, 12,345
    if (BAD_BEFORE.test(pre.slice(-18))) continue;
    if (/^\s*(?:am|pm|miles|points|usd|eur|nights?|passengers?)\b/i.test(post)) continue;
    const near = KEY.test(pre.slice(-40)) || /^\s*(?:is your|is the|will expire|expires)/i.test(post);
    if (!near) continue;
    if (/^(19|20)\d\d$/.test(c) && !/(?:code|otp|passcode)\s*(?:is)?\s*[:\-]?\s*$/i.test(pre)) continue; // a year
    return c;
  }
  return null;
}

// First https link on an allowed host, for forwarding confirmations.
export function pickLink(text, hostOk) {
  for (const m of text.matchAll(/https:\/\/[^\s"'<>)]+/g)) {
    try { const u = new URL(m[0]); if (hostOk(u.hostname.toLowerCase())) return u.href; } catch { /* skip */ }
  }
  return null;
}
