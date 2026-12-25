// Programs the extension may read. Hosts only for programs whose terms do not ban automated reading (checked by a test).
// tier: public | signin | hotel. learn: capture the program's own search answer (sanitised) so a parser can be built.
const PROGRAMS = {
  alaska:          { tier: 'public', hosts: ['alaskaair.com'] },
  virgin_atlantic: { tier: 'public', hosts: ['virginatlantic.com'] },
  etihad:          { tier: 'public', hosts: ['etihad.com'] },
  turkish:         { tier: 'public', hosts: ['turkishairlines.com'] },
  aeromexico:      { tier: 'public', hosts: ['aeromexico.com'] },
  amtrak:          { tier: 'public', hosts: ['amtrak.com'] },
  cathay:          { tier: 'signin', hosts: ['cathaypacific.com'] },
  ana:             { tier: 'signin', hosts: ['ana.co.jp'] },
  qantas:          { tier: 'signin', hosts: ['qantas.com'] },
  lifemiles:       { tier: 'signin', hosts: ['lifemiles.com'] },
  jal:             { tier: 'signin', hosts: ['jal.co.jp'] },
  miles_and_more:  { tier: 'signin', hosts: ['miles-and-more.com'] },
  iberia:          { tier: 'signin', hosts: ['iberia.com'] },
  aer_lingus:      { tier: 'signin', hosts: ['aerlingus.com'] },
  qatar:           { tier: 'signin', hosts: ['qatarairways.com'] },
  emirates:        { tier: 'signin', hosts: ['emirates.com'] },
  tap:             { tier: 'signin', hosts: ['flytap.com'] },
  ihg:             { tier: 'hotel', hosts: ['ihg.com'] },
  i_prefer:        { tier: 'hotel', hosts: ['preferredhotels.com'] },
  hilton:          { tier: 'hotel', hosts: ['hilton.com'] },
  accor:           { tier: 'hotel', hosts: ['accor.com'] },
  lhw:             { tier: 'hotel', hosts: ['lhw.com'] },
};
function programForHost(host) {
  for (const [id, p] of Object.entries(PROGRAMS)) if (p.hosts.some((h) => host === h || host.endsWith('.' + h))) return id;
  return null;
}
if (typeof module !== 'undefined') module.exports = { PROGRAMS, programForHost };
