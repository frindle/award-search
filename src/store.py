"""Small SQLite store: observations from the extension, program visits (pace), blocks, proof dates."""
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Iterable, List, Optional

DB = Path(os.environ.get("AWARD_DATA_DIR", Path(__file__).resolve().parent.parent / "data")) / "award.db"
_SCHEMA = """
create table if not exists obs(id integer primary key, program text, kind text, o text, d text, day text, cabin text,
  payload text, seen real, origin text);
create table if not exists visits(program text, ts real);
create table if not exists blocks(program text, ts real, status int, reason text);
create table if not exists bal(program text primary key, amount int, source text, as_of real, ts real);
create table if not exists jobs(id text primary key, kind text, params text, raw text, ts real);
create table if not exists ctx(program text primary key, o text, d text, day text, cabin text, ts real);
create table if not exists meta(k text primary key, v real);
create table if not exists proof(program text primary key, ts real, note text);
"""


def conn() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.executescript(_SCHEMA)
    return c


def add_obs(program: str, kind: str, o: str, d: str, day: str, cabin: str, rows: list, origin: str, now: Optional[float] = None) -> None:
    now = now or time.time()
    with conn() as c:
        c.execute("delete from obs where program=? and kind=? and o=? and d=? and day=? and cabin=?", (program, kind, o, d, day, cabin))
        c.execute("insert into obs(program,kind,o,d,day,cabin,payload,seen,origin) values(?,?,?,?,?,?,?,?,?)",
                  (program, kind, o, d, day, cabin, json.dumps(rows), now, origin))


def get_obs(kind: str, o: str, d: str, day: str, cabin: str, max_age_s: float = 172800, now: Optional[float] = None) -> List[dict]:
    now = now or time.time()
    with conn() as c:
        cur = c.execute("select program,payload,seen,origin from obs where kind=? and o=? and d=? and day=? and cabin=? and seen>?",
                        (kind, o, d, day, cabin, now - max_age_s))
        return [{"program": p, "rows": json.loads(r), "seen": s, "origin": og} for p, r, s, og in cur]


def get_obs_day(kind: str, day: str, max_age_s: float = 172800, now: Optional[float] = None) -> List[dict]:
    now = now or time.time()
    cur = conn().execute("select program,payload,seen from obs where kind=? and day=? and seen>?", (kind, day, (now or time.time()) - max_age_s))
    return [{"program": p, "rows": json.loads(r), "seen": s} for p, r, s in cur]


def add_visit(program: str, now: Optional[float] = None) -> None:
    with conn() as c:
        c.execute("insert into visits values(?,?)", (program, now or time.time()))


def visits_since(program: str, seconds: float, now: Optional[float] = None) -> List[float]:
    now = now or time.time()
    with conn() as c:
        return [r[0] for r in c.execute("select ts from visits where program=? and ts>? order by ts", (program, now - seconds))]


def add_block(program: str, status: int, reason: str, now: Optional[float] = None) -> None:
    with conn() as c:
        c.execute("insert into blocks values(?,?,?,?)", (program, now or time.time(), status, reason[:80]))


def blocks_since(program: str, seconds: float, now: Optional[float] = None) -> List[float]:
    now = now or time.time()
    with conn() as c:
        return [r[0] for r in c.execute("select ts from blocks where program=? and ts>? order by ts", (program, now - seconds))]


def set_proof(program: str, note: str = "", now: Optional[float] = None) -> None:
    with conn() as c:
        c.execute("insert or replace into proof values(?,?,?)", (program, now or time.time(), note[:120]))


def proofs() -> dict:
    with conn() as c:
        return {p: {"ts": t, "note": n} for p, t, n in c.execute("select program,ts,note from proof")}


def set_balance(program: str, amount: int, source: str, as_of: float, now: Optional[float] = None) -> bool:
    """Newest reading wins (by as_of). Returns True when stored."""
    c = conn()
    with c:
        row = c.execute("select as_of from bal where program=?", (program,)).fetchone()
        if row and row[0] > as_of:
            return False
        c.execute("insert or replace into bal values(?,?,?,?,?)", (program, int(amount), source, as_of, now or time.time()))
    return True


def get_balances() -> dict:
    return {r[0]: {"amount": r[1], "source": r[2], "as_of": r[3]} for r in conn().execute("select program,amount,source,as_of from bal")}


def meta_get(k: str) -> float:
    r = conn().execute("select v from meta where k=?", (k,)).fetchone()
    return r[0] if r else 0.0


def meta_set(k: str, v: float) -> None:
    c = conn()
    with c:
        c.execute("insert or replace into meta values(?,?)", (k, v))


def job_put(jid: str, kind: str, params: dict, raw, now: Optional[float] = None) -> None:
    with conn() as c:
        c.execute("insert or replace into jobs values(?,?,?,?,?)", (jid, kind, json.dumps(params), json.dumps(raw, default=str), now or time.time()))


def job_get(jid: str) -> Optional[dict]:
    r = conn().execute("select kind,params,raw,ts from jobs where id=?", (jid,)).fetchone()
    return {"kind": r[0], "params": json.loads(r[1]), "raw": json.loads(r[2]), "ts": r[3]} if r else None


def job_recent(kind: str, params: dict, max_age_s: float, now: Optional[float] = None) -> Optional[str]:
    r = conn().execute("select id from jobs where kind=? and params=? and ts>? order by ts desc limit 1",
                       (kind, json.dumps(params), (now or time.time()) - max_age_s)).fetchone()
    return r[0] if r else None


def ctx_set(program: str, o: str, d: str, day: str, cabin: str, now: Optional[float] = None) -> None:
    with conn() as c:
        c.execute("insert or replace into ctx values(?,?,?,?,?,?)", (program, o, d, day, cabin, now or time.time()))


def ctx_get(program: str, max_age_s: float = 1800, now: Optional[float] = None) -> Optional[dict]:
    r = conn().execute("select o,d,day,cabin,ts from ctx where program=?", (program,)).fetchone()
    if not r or r[4] < (now or time.time()) - max_age_s:
        return None
    return {"o": r[0], "d": r[1], "day": r[2], "cabin": r[3]}
