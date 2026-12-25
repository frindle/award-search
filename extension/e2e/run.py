"""Real-browser check of the extension. Run ONLY in the sandbox: xvfb-run python extension/e2e/run.py
Loads a test copy of the extension (extra hosts: localhost, 127.0.0.1) in Chromium against a local mock page and the real tool."""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN, TOOL, MOCK = "e2e-token", "http://127.0.0.1:8766", 9100
ALASKA = {"rows": [{"segments": [{"publishingCarrier": {"carrierCode": "AS", "flightNumber": 1}, "departureStation": "JFK",
          "arrivalStation": "HND", "departureTime": "2027-03-10T06:00:00"}],
          "solutions": {"SAVER_BUSINESS": {"cabins": ["BUSINESS"], "atmosPoints": 70000, "seatsRemaining": 2}}}]}
STRIP = {"days": [{"date": "2027-03-10", "miles": 11111}]}  # an unrelated answer that looks like a price: must never reach results
mode = {"block": False}

PAGE = """<!doctype html><title>mock</title><body><input id=code autocomplete=one-time-code><script>
const n = +new URLSearchParams(location.search).get('n') || 12;
(async()=>{for(let i=0;i<n;i++){await fetch('/api/other'+i).then(r=>r.text());}
await fetch('/search/api/flightresults',{method:'POST',body:'{}'}).then(r=>r.text());})();
</script>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body, ct="application/json"):
        b = body.encode(); self.send_response(code); self.send_header("content-type", ct); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path.startswith("/mailbox"): return self.send(200, json.dumps({"codes": [{"program": "alaska", "code": "482913", "age_s": 12}], "confirmations": []}))
        if self.path.startswith("/api/other"): return self.send(200, json.dumps(STRIP))
        return self.send(200, PAGE, "text/html")
    def do_POST(self):
        if mode["block"]: return self.send(403, "{}")
        return self.send(200, json.dumps(ALASKA))


def main():
    work = tempfile.mkdtemp(); ext = os.path.join(work, "ext"); shutil.copytree(ROOT, ext, ignore=shutil.ignore_patterns("e2e", "*.test.js"))
    m = json.load(open(ext + "/manifest.json"))
    for cs in m["content_scripts"]: cs["matches"] += ["http://localhost/*"]
    m["host_permissions"] += ["http://127.0.0.1/*", "http://localhost/*"]
    json.dump(m, open(ext + "/manifest.json", "w"))
    pj = open(ext + "/programs.js").read().replace("hosts: ['alaskaair.com']", "hosts: ['alaskaair.com', 'localhost']"); open(ext + "/programs.js", "w").write(pj)
    data = os.path.join(work, "data"); os.makedirs(data)
    srv = HTTPServer(("127.0.0.1", MOCK), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    repo = os.path.dirname(ROOT)
    env = dict(os.environ, AWARD_DATA_DIR=data, AWARD_EXTENSION_TOKEN=TOKEN, AWARD_CODES_URL=f"http://127.0.0.1:{MOCK}/mailbox", AWARD_CODES_TOKEN="x")
    tool = subprocess.Popen([sys.executable, "-m", "uvicorn", "src.webui.app:app", "--port", "8766", "--log-level", "warning"], cwd=repo, env=env)
    res = {}
    try:
        time.sleep(4)
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(os.path.join(work, "prof"), executable_path="/usr/bin/chromium", headless=False,
                args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}", "--no-sandbox"])
            sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
            sw.evaluate("(a)=>chrome.storage.local.set({tool:a[0],token:a[1],on:{alaska:true}})", [TOOL, TOKEN])
            db = lambda q: sqlite3.connect(data + "/award.db").execute(q).fetchall()
            pg = ctx.new_page(); pg.goto(f"http://localhost:{MOCK}/?n=12"); time.sleep(4)
            res["12 answers: only the search answer filed, once"] = db("select cabin,payload from obs where program='alaska'")
            res["unrelated strip never in results"] = not db("select 1 from obs where payload like '%11111%'")
            res["proof set"] = bool(db("select 1 from proof where program='alaska'"))
            res["visit counted once"] = db("select count(*) from visits where program='alaska'")
            res["code box: value before click"] = pg.input_value("#code")
            pg.wait_for_selector("#code + div", state="attached", timeout=5000)
            # the panel is in a closed shadow root: drive it with real keyboard/mouse next to the box
            box = pg.locator("#code").bounding_box(); pg.mouse.click(box["x"] + 20, box["y"] + box["height"] + 14); time.sleep(7)
            res["code box: still empty after waiting (no auto fill)"] = pg.input_value("#code") == ""
            pg.screenshot(path=os.path.join(work, "panel.png"))
            time.sleep(11)  # gap rule between page loads
            mode["block"] = True; pg2 = ctx.new_page(); pg2.goto(f"http://localhost:{MOCK}/?n=2"); time.sleep(4)
            res["403 recorded at the tool"] = db("select status from blocks where program='alaska'")
            st = sw.evaluate("()=>chrome.storage.local.get(['paused'])"); res["program paused 15 min"] = bool(st["paused"].get("alaska"))
            mode["block"] = False; time.sleep(11)
            before = db("select count(*) from visits where program='alaska'")
            pg3 = ctx.new_page(); pg3.goto(f"http://localhost:{MOCK}/?n=2"); time.sleep(4)
            res["paused: third load refused (no new visit)"] = db("select count(*) from visits where program='alaska'") == before
            shutil.copy(os.path.join(work, "panel.png"), "/tmp/award-e2e-panel.png")
            ctx.close()
    finally:
        tool.terminate(); srv.shutdown()
    for k, v in res.items(): print(k, "=>", v)

main()
