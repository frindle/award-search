const test = require('node:test');
const assert = require('node:assert');
const { parseFor } = require('./parsers.js');

const seg = (n, dep, arr, t) => ({ publishingCarrier: { carrierCode: 'AA', flightNumber: n }, departureStation: dep, arrivalStation: arr, departureTime: t });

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
