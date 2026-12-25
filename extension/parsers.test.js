const test = require('node:test');
const assert = require('node:assert');
const { parseFor } = require('./parsers.js');

const seg = (n, dep, arr, t) => ({ publishingCarrier: { carrierCode: 'AA', flightNumber: n }, departureStation: dep, arrivalStation: arr, departureTime: t });

test('alaska: one row per cabin with its own cabin, lowest fare per cabin, own date and route', () => {
  const j = { rows: [{ segments: [seg(167, 'JFK', 'HND', '2027-03-10T06:00:00')], solutions: {
    REFUNDABLE_BUSINESS: { cabins: ['BUSINESS'], atmosPoints: 75000, seatsRemaining: 1 },
    SAVER_BUSINESS: { cabins: ['BUSINESS'], atmosPoints: 70000, seatsRemaining: 2 },
    REFUNDABLE_MAIN: { cabins: ['COACH'], atmosPoints: 37500, seatsRemaining: 9 } } }] };
  const r = parseFor('alaska', '/search/api/flightresults', j, {});
  assert.equal(r.kind, 'flight');
  assert.deepEqual(r.rows.map((x) => [x.cabin, x.miles, x.date, x.o, x.d, x.direct]).sort(),
    [['business', 70000, '2027-03-10', 'JFK', 'HND', true], ['economy', 37500, '2027-03-10', 'JFK', 'HND', true]]);
});

test('only the program own search call is read: other paths and unparsed programs give null', () => {
  const strip = { data: [{ date: '2027-03-10', miles: 60000, points: 60000 }] };
  assert.equal(parseFor('alaska', '/api/other', strip, {}), null);
  assert.equal(parseFor('etihad', '/airlines/EY/v2/search/air-bounds', strip, {}), null); // 7-day strip trap: no parser, no results
  assert.deepEqual(parseFor('alaska', '/search/api/flightresults', { rows: [{ segments: [], solutions: {} }] }, {}).rows, []);
});

test('ihg: reward plans only, lowest points per night', () => {
  const j = { data: { hotels: [{ hotel: { hotelMnemonic: 'tyoha' }, calendar: [{ start: '2027-03-10', offers: [
    { ratePlanCode: 'IVAN1', checkInPoints: 40000, inventoryTypesAvailable: [{ inventoryTypeCode: 'KDXN' }] },
    { ratePlanCode: 'IVAN3', checkInPoints: 35000 }, { ratePlanCode: 'CASH', checkInPoints: 10 }] }] }] } };
  assert.deepEqual(parseFor('ihg', '/availability/v1/calendar', j, {}).rows, [{ hotel: 'TYOHA', night: '2027-03-10', points: 35000, room: '' }]);
});

test('i prefer and hilton take the hotel from the request or page address', () => {
  const ip = { results: { '2027-03-10': { is_available: true, has_inventory: true, allows_check_in: true, points: '30000' }, '2027-03-11': { is_available: false, points: '1' } } };
  assert.equal(parseFor('i_prefer', '/rate-calendar/v2', ip, { url: 'https://ptgapis.com/rate-calendar/v2?propertyCode=PARHD&rateCode=IPPOINTS' }).rows[0].points, 30000);
  assert.deepEqual(parseFor('i_prefer', '/rate-calendar/v2', ip, { url: 'https://ptgapis.com/rate-calendar/v2' }).rows, []);
  const h = { data: { hotel: { shopCalendarAvail: { calendars: [{ arrivalDate: '2027-03-10', roomRate: { dailyRmPointsRate: 50000, ratePlan: { ratePlanName: 'Standard Room Reward' } } }, { arrivalDate: '2027-03-11', roomRate: null }] } } } };
  const r = parseFor('hilton', '/graphql/customer', h, { page: 'https://www.hilton.com/en/hotels/tyocici-conrad-tokyo/' });
  assert.deepEqual(r.rows, [{ hotel: 'TYOCICI', night: '2027-03-10', points: 50000, room: 'Standard Room Reward' }]);
});
