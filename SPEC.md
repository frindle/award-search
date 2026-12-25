# Award Search

A private web tool: enter a trip (or a hotel stay) and get an answer, or a clear next step, from each of the 34 Chase, Amex and Bilt transfer partners (24 airlines, 9 hotel programs, Amtrak).

## How a program is searched (config/programs.yml)
- service: seats.aero and Rooms.aero APIs (cached data, Pro key), plus a link to open the program and confirm.
- calendar: a public calendar read with a plain request (Cathay, ANA, Qantas).
- reader: a browser extension in the user's own browser records the answer a program page itself receives.
- signin: same, after the user signs in by hand. "Learn mode" saves only the answer body of the program's own search call, with cookies, headers, tokens, names and balances removed, so a parser can be built. A parser is "not proven yet" until a real capture passes.

## Rules
- Never: hiding automation, solving CAPTCHAs, rotating addresses, storing or typing airline passwords, booking or transferring points, retrying past a block.
- A challenge, sign-in page, 403, 429 or 503 stops that program and is shown. Pace limits live in `src/pace.py`; every visit is counted per program.
- If a program's terms ban automated reading, its adapter ships off and the program is listed for the owner to decide.
- Every program ends in one state: seats, none, not searched, needs sign-in, failed. An error is never shown as "no seats".
- Transfer ratios are in config/transfer_partners.yml. Before any transfer hint: confirm the seat first, transfers cannot be undone.

## Parts
- `workers/award-codes`: Cloudflare Email Worker that holds one-time codes for 10 minutes.
- `src/`: FastAPI app (`src/webui`), clients (`seats_aero.py`, `rooms_aero.py`), search (`award_search.py`).
- `extension/`: Manifest V3 extension, plain JavaScript.

## Settings (environment)
SEATS_AERO_API_KEY, AWARD_EXTENSION_TOKEN (extension to app), AWARD_CODES_URL and AWARD_CODES_TOKEN (mailbox; both empty hides the feature), AWARD_DATA_DIR.
