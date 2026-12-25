// One parser per program, tied to that program's own search call. Results come only from here, never from a guess:
// findRows in lib.js is for learn mode. Shapes are copied from public MIT code (kevchentw/awardbuddy), not from
// a captured answer, so every parser stays "not proven yet" until a real sample passes.
(function (root) {
  const CAB = { F: 'first', J: 'business', N: 'premium', Y: 'economy' };
  const SEG_CAB = { FIRST: 'F', BUSINESS: 'J', 'PREMIUM-COACH': 'N', COACH: 'Y' };
  const ymd = (s) => (typeof s === 'string' && /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(0, 10) : null);

  function fareCabin(key, sol) {
    const k = String(key).toUpperCase();
    if (k.includes('FIRST')) return 'F';
    if (k.includes('BUSINESS')) return 'J';
    if (k.includes('PREMIUM')) return 'N';
    if (/MAIN|COACH|ECONOMY/.test(k)) return 'Y';
    return SEG_CAB[(sol.cabins || [])[0]];
  }

  // Alaska: POST /search/api/flightresults, rows[].solutions{KEY:{atmosPoints,seatsRemaining,cabins}}, rows[].segments[]
  function alaska(j) {
    const out = [];
    for (const row of (j && j.rows) || []) {
      const segs = row.segments || [];
      if (!segs.length) continue;
      const date = ymd(segs[0].departureTime);
      const best = {};
      for (const [key, sol] of Object.entries(row.solutions || {})) {
        const c = fareCabin(key, sol);
        if (c && sol.atmosPoints > 0 && (!best[c] || sol.atmosPoints < best[c].atmosPoints)) best[c] = sol;
      }
      for (const [c, sol] of Object.entries(best)) {
        if (!date) continue;
        out.push({ date, cabin: CAB[c], miles: sol.atmosPoints, taxes: null, seats: sol.seatsRemaining || null,
          airlines: [...new Set(segs.map((s) => (s.publishingCarrier || {}).carrierCode).filter(Boolean))].slice(0, 6),
          direct: segs.length === 1, o: segs[0].departureStation, d: segs[segs.length - 1].arrivalStation });
      }
    }
    return out;
  }

  // IHG: apis.ihg.com/availability/v1/calendar, data.hotels[].calendar[].offers[] with checkInPoints (reward rate plans only)
  const IHG_PLANS = ['IVAN1', 'IVAN3', 'IVAN5', 'IVAN6', 'IVAN7', 'IVANI'];
  function ihg(j) {
    const out = [];
    for (const h of ((j && j.data) || {}).hotels || []) {
      const hotel = ((h.hotel || {}).hotelMnemonic || '').toUpperCase();
      for (const day of h.calendar || []) {
        const best = (day.offers || []).filter((o) => IHG_PLANS.includes(o.ratePlanCode) && o.checkInPoints > 0)
          .sort((a, b) => a.checkInPoints - b.checkInPoints)[0];
        if (hotel && day.start && best) out.push({ hotel, night: ymd(day.start), points: best.checkInPoints, room: String(((best.inventoryTypesAvailable || [])[0] || {}).inventoryTypeCode || '') });
      }
    }
    return out.filter((r) => r.night);
  }

  // I Prefer: ptgapis.com/rate-calendar/v2?propertyCode=XXXXX&rateCode=IPPOINTS, results{date:{is_available,has_inventory,allows_check_in,points}}
  function iprefer(j, ctx) {
    const hotel = (/[?&]propertyCode=([A-Za-z0-9]{5})\b/.exec(ctx.url || '') || [])[1];
    const days = j && j.results;
    if (!hotel || !days || typeof days !== 'object' || Array.isArray(days)) return [];
    return Object.entries(days).filter(([d, n]) => ymd(d) && n && n.is_available && n.has_inventory && n.allows_check_in && Number(n.points) > 0)
      .map(([d, n]) => ({ hotel: hotel.toUpperCase(), night: d, points: Number(n.points), room: '' }));
  }

  // Hilton: POST /graphql/customer, data.hotel.shopCalendarAvail.calendars[].{arrivalDate,roomRate.dailyRmPointsRate}; hotel code from the page address
  function hilton(j, ctx) {
    const u = ctx.page || '';
    const hotel = (/[?&]ctyhocn=([A-Za-z]{7})/.exec(u) || /\/hotels\/([a-z]{7})(?:-|\/|$)/i.exec(u) || [])[1];
    const days = (((j && j.data) || {}).hotel || {}).shopCalendarAvail;
    if (!hotel || !days) return [];
    return (days.calendars || []).filter((c) => ymd(c.arrivalDate) && c.roomRate && c.roomRate.dailyRmPointsRate > 0)
      .map((c) => ({ hotel: hotel.toUpperCase(), night: c.arrivalDate, points: c.roomRate.dailyRmPointsRate, room: String((c.roomRate.ratePlan || {}).ratePlanName || '') }));
  }

  const PARSERS = {
    alaska: { kind: 'flight', path: /\/search\/api\/flightresults$/, parse: alaska },
    ihg: { kind: 'hotel', path: /\/availability\/v1\/calendar$/, parse: ihg },
    i_prefer: { kind: 'hotel', path: /\/rate-calendar\/v2$/, parse: iprefer },
    hilton: { kind: 'hotel', path: /\/graphql\/customer$/, parse: hilton },
  };

  // Returns {kind, rows} when this program has a parser for this call, else null.
  function parseFor(program, path, json, ctx) {
    const p = PARSERS[program];
    if (!p || !p.path.test(path)) return null;
    return { kind: p.kind, rows: p.parse(json, ctx || {}).slice(0, 400) };
  }

  root.AwardParsers = { PARSERS, parseFor };
  if (typeof module !== 'undefined') module.exports = root.AwardParsers;
})(typeof self !== 'undefined' ? self : globalThis);
