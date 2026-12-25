// Sender domains (suffix match, so mail.united.com matches united.com).
export const PROGRAM_DOMAINS = {
  aer_lingus: ['aerlingus.com'],
  aeromexico: ['aeromexico.com'],
  aeroplan: ['aircanada.com'],
  flying_blue: ['airfrance.com', 'klm.com', 'flyingblue.com', 'airfrance.us'],
  alaska: ['alaskaair.com', 'atmosrewards.com'],
  ana: ['ana.co.jp', 'ana.com'],
  lifemiles: ['lifemiles.com', 'avianca.com'],
  british_airways: ['britishairways.com', 'ba.com', 'avios.com'],
  cathay: ['cathaypacific.com'],
  delta: ['delta.com'],
  emirates: ['emirates.com'],
  etihad: ['etihad.com', 'etihadguest.com'],
  iberia: ['iberia.com'],
  jal: ['jal.com', 'jal.co.jp'],
  jetblue: ['jetblue.com'],
  miles_and_more: ['miles-and-more.com', 'lufthansa.com'],
  qantas: ['qantas.com', 'qantas.com.au'],
  qatar: ['qatarairways.com'],
  singapore: ['singaporeair.com'],
  southwest: ['southwest.com', 'wnco.com'],
  tap: ['flytap.com', 'tap.pt', 'tapairportugal.com'],
  turkish: ['turkishairlines.com', 'thy.com'],
  united: ['united.com', 'mail.united.com'],
  virgin_atlantic: ['virginatlantic.com', 'virgin-atlantic.com'],
  accor: ['accor.com', 'all.accor.com'],
  choice: ['choicehotels.com'],
  hilton: ['hilton.com'],
  hyatt: ['hyatt.com'],
  ihg: ['ihg.com'],
  i_prefer: ['iprefer.com', 'preferredhotels.com'],
  lhw: ['lhw.com'],
  marriott: ['marriott.com'],
  wyndham: ['wyndhamhotels.com', 'wyndham.com'],
  amtrak: ['amtrak.com'],
};

// Mail providers and alias services whose forwarding-confirmation mail must reach the user.
export const CONFIRM_DOMAINS = [
  'google.com', 'gmail.com', 'outlook.com', 'live.com', 'microsoft.com', 'yahoo.com',
  'icloud.com', 'apple.com', 'proton.me', 'protonmail.com', 'fastmail.com', 'fastmail.fm',
  'simplelogin.io', 'simplelogin.com', 'addy.io', 'anonaddy.com', 'duck.com', 'mozilla.com',
  'firefox.com', 'cloudflare.com', 'tuta.com', 'tutanota.com', 'tutao.de',
];

export const hostMatches = (host, domain) => host === domain || host.endsWith('.' + domain);

export function programForDomain(host) {
  for (const [id, doms] of Object.entries(PROGRAM_DOMAINS)) {
    if (doms.some((d) => hostMatches(host, d))) return id;
  }
  return null;
}
export const isConfirmDomain = (host) => CONFIRM_DOMAINS.some((d) => hostMatches(host, d));
