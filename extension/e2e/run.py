"""Real-browser check of the extension. Run ONLY in the sandbox: xvfb-run python extension/e2e/run.py
Loads a test copy of the extension (extra hosts: localhost, 127.0.0.1) in Chromium against a local mock page and the real tool."""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN, TOOL, MOCK = "e2e-token", "http://127.0.0.1:8766", 9100
IHG = {"data": {"hotels": [{"hotel": {"hotelMnemonic": "tyoha"}, "calendar": [{"start": "2027-03-10", "offers": [{"ratePlanCode": "IVAN1", "checkInPoints": 40000}]}]}]}}
STRIP = {"days": [{"date": "2027-03-10", "miles": 11111}]}  # unrelated answer that looks like a price: must never reach results
SECRETS = {"offers": [{"date": "2027-03-10", "miles": 50000, "cookie": "sid=abc", "email": "someone@example.com", "memberNumber": "1234567890",
           "note": "ref AB1234567890", "authToken": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijk", "firstName": "Sam"}]}
mode = {"block": False}

PAGE = """<!doctype html><title>mock</title><body><input id=code autocomplete=one-time-code><script>
const n = +new URLSearchParams(location.search).get('n') || 12;
(async()=>{for(let i=0;i<n;i++){await fetch('/api/other'+i).then(r=>r.text());}
await fetch('/availability/v1/calendar',{method:'POST',body:'{}'}).then(r=>r.text());
await fetch('/airlines/EY/v2/search/air-bounds',{method:'POST',body:'{}'}).then(r=>r.text());})();
</script>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body, ct="application/json"):
        b = body.encode(); self.send_response(code); self.send_header("content-type", ct); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path.startswith("/mailbox"): return self.send(200, json.dumps({"codes": [{"program": "ihg", "code": "482913", "age_s": 12}], "confirmations": []}))
        if self.path.startswith("/api/other"): return self.send(200, json.dumps(STRIP))
        return self.send(200, PAGE, "text/html")
    def do_POST(self):
        if mode["block"]: return self.send(403, "{}")
        if "air-bounds" in self.path: return self.send(200, json.dumps(SECRETS))
        return self.send(200, json.dumps(IHG))


def main():
    work = tempfile.mkdtemp(); ext = os.path.join(work, "ext"); shutil.copytree(ROOT, ext, ignore=shutil.ignore_patterns("e2e", "*.test.js"))
    m = json.load(open(ext + "/manifest.json"))
    for cs in m["content_scripts"]: cs["matches"] += ["http://localhost/*", "http://127.0.0.1/*"]
    m["host_permissions"] += ["http://127.0.0.1/*", "http://localhost/*"]
    json.dump(m, open(ext + "/manifest.json", "w"))
    pj = open(ext + "/programs.js").read().replace("hosts: ['ihg.com']", "hosts: ['ihg.com', 'localhost']").replace("hosts: ['etihad.com']", "hosts: ['etihad.com', '127.0.0.1']"); open(ext + "/programs.js", "w").write(pj)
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
            sw.evaluate("(a)=>chrome.storage.local.set({tool:a[0],token:a[1],on:{ihg:true}})", [TOOL, TOKEN])
            db = lambda q: sqlite3.connect(data + "/award.db").execute(q).fetchall()
            pg = ctx.new_page(); pg.goto(f"http://localhost:{MOCK}/?n=12"); time.sleep(4)
            res["12 answers: ihg answer filed once"] = db("select kind,o,day,payload from obs where program='ihg'")
            res["unrelated strip never in results"] = not db("select 1 from obs where payload like '%11111%'")
            res["proof set"] = bool(db("select 1 from proof where program='ihg'"))
            res["visit counted once"] = db("select count(*) from visits where program='ihg'")
            res["code box empty before click"] = pg.input_value("#code") == ""
            pg.wait_for_selector("#code + div", state="attached", timeout=5000)
            time.sleep(7); res["code box still empty after waiting (no auto fill)"] = pg.input_value("#code") == ""
            box = pg.locator("#code").bounding_box()  # the panel sits in a closed shadow root: click with the real mouse on its button
            pg.mouse.click(box["x"] + 75, box["y"] + box["height"] + 23); time.sleep(3)  # "Wait for a code"
            res["code panel shows the code, box still empty"] = pg.input_value("#code") == ""
            pg.screenshot(path="/tmp/award-e2e-panel.png")
            pg.mouse.click(box["x"] + 205, box["y"] + box["height"] + 23); time.sleep(1)  # "Fill it in"
            res["Fill it in click fills the code"] = pg.input_value("#code") == "482913"
            # learn mode on etihad (no parser): one capture, exported file has no secrets
            sw.evaluate("()=>chrome.storage.local.set({on:{ihg:true,etihad:true},learn:{etihad:true}})")
            pg4 = ctx.new_page(); pg4.goto(f"http://127.0.0.1:{MOCK}/?n=1"); time.sleep(5)
            cap = sw.evaluate("()=>chrome.storage.local.get(['captures'])")["captures"].get("etihad", [])
            blob = json.dumps(cap)
            res["learn: capture kept"] = len(cap) >= 1 and "50000" in blob
            bad = [w for w in ("sid=abc", "someone@example.com", "1234567890", "eyJhbGci", "Sam") if w in blob]
            res["learn: export has no cookie, email, member number, 9+ digit number, token, name"] = not bad
            res["learn: ihg unaffected (no learn flag)"] = not sw.evaluate("()=>chrome.storage.local.get(['captures'])")["captures"].get("ihg")
            time.sleep(11)
            mode["block"] = True; pg2 = ctx.new_page(); pg2.goto(f"http://localhost:{MOCK}/?n=2"); time.sleep(4)
            res["403 recorded at the tool"] = db("select status from blocks where program='ihg'")
            st = sw.evaluate("()=>chrome.storage.local.get(['paused'])"); res["program paused 15 min"] = bool(st["paused"].get("ihg"))
            mode["block"] = False; time.sleep(16)
            before = db("select count(*) from visits where program='ihg'")
            pg3 = ctx.new_page(); pg3.goto(f"http://localhost:{MOCK}/?n=2"); time.sleep(4)
            res["paused: later load refused (no new visit)"] = db("select count(*) from visits where program='ihg'") == before
            ctx.close()
    finally:
        tool.terminate(); srv.shutdown()
    for k, v in res.items(): print(k, "=>", v)

main()
