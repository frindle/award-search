// Reads a points balance only when the number sits right next to balance wording.
// Earned, needed, expiring, bonus, offer and previous-balance numbers are skipped, and so are dates.
// "Total miles" alone is not a balance: receipts use it for the price or the distance.
const WORD = '(?:(?:current|total|mileage|miles|points|award|available|account)\\s+)?(?:balance|miles available|points available|available miles|available points)';
const NUM = '(?<![\\d.,/-])(?<!\\d )(\\d{1,3}(?:,\\d{3})+|\\d{1,9})(?![\\d,.]*\\d)(?![./-]\\d)(?! \\d{3}\\b)';
const UNIT = '(?:\\s*(?:miles|points|pts|avios|skymiles|asia miles|krisflyer miles|aeroplan points))?';
const AFTER = new RegExp(WORD + '\\s*(?:is|are|of|:|-|\u2013|=)?\\s*(?:is)?\\s*' + NUM + UNIT, 'gi');
const BEFORE = new RegExp(NUM + '\\s*(?:miles|points|pts|avios)\\s+(?:available|balance)', 'gi');
const SKIP_BEFORE = /(?:earn|earned|need|needed|expir|bonus|short|redeem|spend|worth|only|more|extra|save|offer|up to|per|every|minimum|from|previous|prior|last|old|opening|beginning|starting)\w*\W{0,3}$/i;
const SKIP_AFTER = /^\s*(?:miles|points|pts|avios)?\s*(?:earned|needed|expir|bonus|more|short|will|to expire|are expiring)/i;

export function pickBalance(text) {
  const t = text.replace(/\s+/g, ' ');
  for (const re of [AFTER, BEFORE]) {
    re.lastIndex = 0;
    let m;
    while ((m = re.exec(t))) {
      const start = m.index, end = start + m[0].length;
      if (SKIP_BEFORE.test(t.slice(Math.max(0, start - 30), start))) continue;
      if (SKIP_AFTER.test(t.slice(end, end + 30))) continue;
      const num = m[1].replace(/,/g, '');
      if (/[$€£]/.test(t.slice(Math.max(0, start - 3), start))) continue;
      return Number(num);
    }
  }
  return null;
}
