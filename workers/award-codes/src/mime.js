// Minimal MIME reader: enough to get From and the readable text. Not a general parser.
const dec = (bytes, cs) => { try { return new TextDecoder(cs || 'utf-8').decode(bytes); } catch { return new TextDecoder().decode(bytes); } };
const latin = (s) => Uint8Array.from(s, (c) => c.charCodeAt(0) & 255);

function splitHead(raw) {
  const m = /\r?\n\r?\n/.exec(raw);
  const head = m ? raw.slice(0, m.index) : raw;
  const body = m ? raw.slice(m.index + m[0].length) : '';
  const headers = {};
  for (const line of head.replace(/\r?\n[ \t]+/g, ' ').split(/\r?\n/)) {
    const i = line.indexOf(':');
    if (i > 0) headers[line.slice(0, i).toLowerCase()] ??= line.slice(i + 1).trim();
  }
  return { headers, body };
}

function decodeBody(body, enc, charset) {
  enc = (enc || '').toLowerCase();
  if (enc === 'base64') {
    try { return dec(Uint8Array.from(atob(body.replace(/\s+/g, '')), (c) => c.charCodeAt(0)), charset); } catch { return ''; }
  }
  if (enc === 'quoted-printable') {
    const s = body.replace(/=\r?\n/g, '').replace(/=([0-9A-Fa-f]{2})/g, (_, h) => String.fromCharCode(parseInt(h, 16)));
    return dec(latin(s), charset);
  }
  return body;
}

const param = (v, name) => new RegExp(name + '="?([^";]+)"?', 'i').exec(v || '')?.[1];

export function textOf(raw, depth = 0) {
  const { headers, body } = splitHead(raw);
  const ct = headers['content-type'] || 'text/plain';
  if (/^multipart\//i.test(ct) && depth < 4) {
    const b = param(ct, 'boundary');
    if (!b) return '';
    return body.split('--' + b).slice(1).map((p) => textOf(p.replace(/^\r?\n/, ''), depth + 1)).join('\n');
  }
  if (!/^text\/(plain|html)/i.test(ct)) return '';
  const text = decodeBody(body, headers['content-transfer-encoding'], param(ct, 'charset'));
  return /^text\/html/i.test(ct) ? htmlToText(text) : text;
}

export function htmlToText(h) {
  return h
    .replace(/<(style|script)[\s\S]*?<\/\1>/gi, ' ')
    .replace(/<a\s[^>]*href="([^"]+)"[^>]*>/gi, ' $1 ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/&#(\d+);/g, (_, n) => String.fromCharCode(+n));
}

const hostOf = (v) => ((/<([^>]+)>/.exec(v || '')?.[1] || (v || '').trim()).split('@').pop() || '').toLowerCase().replace(/[^a-z0-9.-]/g, '');

// addy.io rewrites From to the alias and puts the real sender in its own header.
export function parseMail(raw) {
  const { headers } = splitHead(raw);
  const sent = Date.parse(headers.date || '');
  return { fromHost: hostOf(headers['x-anonaddy-original-sender'] || headers.from), text: textOf(raw), sentMs: Number.isFinite(sent) ? sent : null };
}
