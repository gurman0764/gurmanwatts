#!/usr/bin/env python3
"""
Overlap - Bucket List Match (backend)

Python standard library only (http.server + sqlite3). No pip install needed.

    python server.py            then open  http://localhost:8000

Environment variables (all optional):
    PORT          default 8000
    HOST          default 127.0.0.1   (use 0.0.0.0 when deploying)
    OVERLAP_DB    default ./overlap.db
"""
import difflib
import json
import mimetypes
import os
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")
DB_PATH = os.environ.get("OVERLAP_DB", os.path.join(ROOT, "overlap.db"))
PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "127.0.0.1")

MATCH_MIN = 0.5          # similarity needed to count two dreams as a match
MAX_ITEMS = 100          # dreams per person
MAX_BODY = 100_000       # bytes

CATEGORIES = [
    "Travel", "Adventure", "Food & Drink", "Learning", "Fitness",
    "Creative", "Money & Home", "Giving Back", "Just for Fun",
]

# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    token TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    category TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    item_a INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    item_b INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    target_date TEXT,
    budget INTEGER,
    notes TEXT NOT NULL DEFAULT '',
    steps TEXT NOT NULL,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (item_a, item_b)
);
"""


def db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with closing(db()) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        conn.commit()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------
# Matching: finds shared dreams even when worded differently
# --------------------------------------------------------------------------
STOPWORDS = set("""
a an the to in of on at for and or my our your i we us me want wants wanted would like love
go going visit see try do doing have get be with some one day once life before die ever
together trip experience explore watch a lot more really actually must should could can
""".split())

PHRASES = {
    "northern lights": "aurora", "aurora borealis": "aurora",
    "hot air balloon": "balloon", "bungee jumping": "bungee", "bungee jump": "bungee",
    "taj mahal": "tajmahal", "mount everest": "everest", "everest base camp": "everest",
    "road trip": "roadtrip", "scuba diving": "scuba", "sky diving": "skydive",
    "paragliding": "paraglide", "white water rafting": "rafting", "river rafting": "rafting",
}

GROUPS = [
    "learn lesson lessons class classes course courses teach",
    "skydive skydiving parachute parachuting",
    "scuba dive diving snorkel snorkeling snorkelling",
    "hike hiking trek trekking",
    "bike bicycle cycle cycling biking",
    "surf surfing",
    "marathon run running",
    "swim swimming",
    "guitar guitars",
    "cook cooking bake baking",
    "photo photos photography photograph",
    "paint painting draw drawing sketch",
    "write writing book novel",
    "sing singing",
    "dance dancing",
    "japan tokyo kyoto osaka",
    "france paris",
    "italy rome venice",
    "switzerland swiss alps",
    "usa america newyork",
    "uk england london",
    "uae dubai",
    "bali indonesia",
    "ladakh leh",
    "kerala munnar alleppey",
    "rajasthan jaipur udaipur jodhpur",
    "himachal manali shimla spiti",
    "kashmir srinagar",
    "andaman havelock",
    "everest himalaya himalayas",
    "aurora lights",
    "car drive driving",
    "house home flat apartment",
    "business startup company",
    "pet dog puppy adopt",
]
CANON = {}
for _g in GROUPS:
    _words = _g.split()
    for _w in _words:
        CANON[_w] = _words[0]


def norm_text(s):
    s = re.sub(r"[^a-z0-9 ]+", " ", s.lower())
    s = re.sub(r"\s+", " ", s).strip()
    for phrase, repl in PHRASES.items():
        s = s.replace(phrase, repl)
    return s


def stem(w):
    if len(w) > 5 and w.endswith("ing"):
        return w[:-3]
    if len(w) > 4 and w.endswith("ed"):
        return w[:-2]
    if len(w) > 4 and w.endswith("es"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def tokens(s):
    out = set()
    for w in norm_text(s).split():
        if w in STOPWORDS:
            continue
        w = CANON.get(w) or CANON.get(stem(w)) or stem(w)
        out.add(w)
    return out


def fuzzy_matches(ta, tb):
    """Count tokens in ta that have a close partner in tb (handles typos)."""
    pool = list(tb)
    used = set()
    matched = 0
    for x in ta:
        best, best_j = 0.0, None
        for j, y in enumerate(pool):
            if j in used:
                continue
            r = 1.0 if x == y else difflib.SequenceMatcher(None, x, y).ratio()
            if r > best:
                best, best_j = r, j
        if best >= 0.82 and best_j is not None:
            used.add(best_j)
            matched += 1
    return matched


def similarity(a, b):
    na, nb = norm_text(a), norm_text(b)
    if na == nb:
        return 1.0
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    m = fuzzy_matches(ta, tb)
    if m == 0:
        return 0.0
    jaccard = m / (len(ta) + len(tb) - m)
    contain = 0.78 * m / min(len(ta), len(tb))
    return round(min(max(jaccard, contain), 0.99), 2)


def match_kind(score):
    if score >= 1.0:
        return "exact"
    if score >= 0.8:
        return "close"
    return "similar"


# --------------------------------------------------------------------------
# Do-it-together plan templates
# --------------------------------------------------------------------------
PLAN_TEMPLATES = {
    "Travel": ["Agree on dates that work for both of you", "Set a budget and start a shared savings pot",
               "Book tickets and stays", "Sketch the first three days", "Go, and take one photo each"],
    "Adventure": ["Check age, fitness and safety requirements", "Pick a licensed operator and read recent reviews",
                  "Book a slot and confirm the weather window", "Sort out gear and a backup plan",
                  "Do it, then write down how it felt"],
    "Food & Drink": ["Pick the place, dish or class", "Check opening days and booking rules",
                     "Reserve a table or a seat", "Decide what each of you will order",
                     "Eat it, then rate it together"],
    "Learning": ["Choose a course, teacher or book", "Fix a weekly slot you both protect",
                 "Do the first session together", "Set a checkpoint one month in",
                 "Show each other what you can do now"],
    "Fitness": ["Set the goal and the date", "Pick a simple training plan", "Train twice a week together",
                "Do a trial run or test day", "Do the real thing and celebrate"],
    "Creative": ["Decide what you will make", "Collect materials or book a studio", "Block out a weekend for it",
                 "Make a rough first version", "Finish it and share it"],
    "Money & Home": ["Write down the number and the deadline", "Agree how much each of you adds",
                     "Open a shared account or tracker", "Review progress every month",
                     "Reach the goal and mark the day"],
    "Giving Back": ["Pick a cause you both care about", "Find a local group or drive", "Sign up for a first date",
                    "Show up together", "Plan the next time"],
    "Just for Fun": ["Pick a date", "Sort out tickets or bookings", "Invite anyone who should be there",
                     "Do it", "Keep one memory from the day"],
}

# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def clean(value, label, lo, hi):
    if not isinstance(value, str):
        raise ApiError(400, f"{label} is required.")
    value = re.sub(r"\s+", " ", value).strip()
    value = "".join(ch for ch in value if ch.isprintable())
    if len(value) < lo or len(value) > hi:
        raise ApiError(400, f"{label} must be {lo} to {hi} characters.")
    return value


def new_code(conn):
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        if not conn.execute("SELECT 1 FROM rooms WHERE code = ?", (code,)).fetchone():
            return code


def item_dict(row):
    return {"id": row["id"], "text": row["text"], "category": row["category"]}


def get_partner(conn, me):
    return conn.execute(
        "SELECT * FROM members WHERE room_id = ? AND id != ? ORDER BY id LIMIT 1",
        (me["room_id"], me["id"]),
    ).fetchone()


def plan_progress(plan_row):
    steps = json.loads(plan_row["steps"])
    done = sum(1 for s in steps if s.get("done"))
    return len(steps), done


def plan_summary(plan_row):
    total, done = plan_progress(plan_row)
    steps = json.loads(plan_row["steps"])
    nxt = next((s["text"] for s in steps if not s.get("done")), None)
    return {
        "id": plan_row["id"], "steps_total": total, "steps_done": done,
        "completed_at": plan_row["completed_at"], "target_date": plan_row["target_date"],
        "next_step": nxt,
    }


def compute_matches(conn, me, partner):
    """Pair up dreams. Pairs that already have a plan stay locked in."""
    if not partner:
        return []
    mine = conn.execute("SELECT * FROM items WHERE member_id = ? ORDER BY id", (me["id"],)).fetchall()
    theirs = conn.execute("SELECT * FROM items WHERE member_id = ? ORDER BY id", (partner["id"],)).fetchall()
    mine_by_id = {r["id"]: r for r in mine}
    theirs_by_id = {r["id"]: r for r in theirs}
    plans = conn.execute("SELECT * FROM plans WHERE room_id = ?", (me["room_id"],)).fetchall()
    plan_by_pair = {}
    for p in plans:
        plan_by_pair[(p["item_a"], p["item_b"])] = p
        plan_by_pair[(p["item_b"], p["item_a"])] = p

    pairs, used_a, used_b = [], set(), set()
    for p in plans:  # locked pairs first
        for mine_id, their_id in ((p["item_a"], p["item_b"]), (p["item_b"], p["item_a"])):
            if mine_id in mine_by_id and their_id in theirs_by_id:
                a, b = mine_by_id[mine_id], theirs_by_id[their_id]
                pairs.append((similarity(a["text"], b["text"]), a, b))
                used_a.add(mine_id)
                used_b.add(their_id)

    cands = []
    for a in mine:
        if a["id"] in used_a:
            continue
        for b in theirs:
            if b["id"] in used_b:
                continue
            s = similarity(a["text"], b["text"])
            if s >= MATCH_MIN:
                cands.append((s, a, b))
    cands.sort(key=lambda t: (-t[0], t[1]["id"], t[2]["id"]))
    for s, a, b in cands:
        if a["id"] in used_a or b["id"] in used_b:
            continue
        used_a.add(a["id"])
        used_b.add(b["id"])
        pairs.append((s, a, b))

    out = []
    for s, a, b in pairs:
        plan = plan_by_pair.get((a["id"], b["id"]))
        out.append({
            "key": f'{a["id"]}-{b["id"]}',
            "score": s,
            "kind": match_kind(s),
            "category": a["category"],
            "mine": item_dict(a),
            "theirs": item_dict(b),
            "plan": plan_summary(plan) if plan else None,
        })
    out.sort(key=lambda m: (-m["score"], m["mine"]["id"]))
    return out


def compute_progress(conn, me, partner, matches):
    plans = conn.execute("SELECT * FROM plans WHERE room_id = ?", (me["room_id"],)).fetchall()
    steps_total = steps_done = completed = 0
    for p in plans:
        total, done = plan_progress(p)
        steps_total += total
        steps_done += done
        if p["completed_at"]:
            completed += 1
    my_items = conn.execute("SELECT COUNT(*) FROM items WHERE member_id = ?", (me["id"],)).fetchone()[0]
    partner_items = 0
    if partner:
        partner_items = conn.execute("SELECT COUNT(*) FROM items WHERE member_id = ?", (partner["id"],)).fetchone()[0]
    return {
        "my_items": my_items,
        "partner_items": partner_items,
        "matches": len(matches),
        "plans_started": len(plans),
        "steps_total": steps_total,
        "steps_done": steps_done,
        "completed": completed,
        "percent": round(100 * steps_done / steps_total) if steps_total else 0,
    }


def build_state(conn, me):
    room = conn.execute("SELECT * FROM rooms WHERE id = ?", (me["room_id"],)).fetchone()
    partner = get_partner(conn, me)
    items = conn.execute("SELECT * FROM items WHERE member_id = ? ORDER BY id DESC", (me["id"],)).fetchall()
    matches = compute_matches(conn, me, partner)
    matched_ids = {m["mine"]["id"] for m in matches}
    my_items = []
    for r in items:
        d = item_dict(r)
        d["matched"] = r["id"] in matched_ids
        my_items.append(d)
    return {
        "room": {"code": room["code"]},
        "me": {"id": me["id"], "name": me["name"]},
        "partner": {"name": partner["name"]} if partner else None,
        "categories": CATEGORIES,
        "items": my_items,
        "matches": matches,
        "progress": compute_progress(conn, me, partner, matches),
    }


def plan_full(conn, me, plan_row):
    partner = get_partner(conn, me)
    a = conn.execute("SELECT * FROM items WHERE id = ?", (plan_row["item_a"],)).fetchone()
    b = conn.execute("SELECT * FROM items WHERE id = ?", (plan_row["item_b"],)).fetchone()
    mine, theirs = (a, b) if a["member_id"] == me["id"] else (b, a)
    return {
        "id": plan_row["id"],
        "title": plan_row["title"],
        "category": plan_row["category"],
        "target_date": plan_row["target_date"],
        "budget": plan_row["budget"],
        "notes": plan_row["notes"],
        "steps": json.loads(plan_row["steps"]),
        "completed_at": plan_row["completed_at"],
        "mine_text": mine["text"],
        "theirs_text": theirs["text"],
        "partner_name": partner["name"] if partner else "",
    }


def clean_steps(value):
    if not isinstance(value, list) or len(value) > 20:
        raise ApiError(400, "A plan can have up to 20 steps.")
    out = []
    for s in value:
        if not isinstance(s, dict):
            raise ApiError(400, "Invalid step.")
        text = clean(s.get("text"), "Step", 1, 140)
        out.append({"text": text, "done": bool(s.get("done"))})
    return out


# --------------------------------------------------------------------------
# HTTP handler
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "Overlap/1.0"

    def log_message(self, fmt, *args):
        if os.environ.get("OVERLAP_QUIET"):
            return
        super().log_message(fmt, *args)

    # ----- plumbing -----
    def send_json(self, status, data):
        raw = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ApiError(413, "Request too large.")
        if length == 0:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "Invalid JSON.")
        if not isinstance(data, dict):
            raise ApiError(400, "Expected a JSON object.")
        return data

    def current_member(self, conn):
        auth = self.headers.get("Authorization", "")
        token = auth[7:].strip() if auth.startswith("Bearer ") else ""
        row = conn.execute("SELECT * FROM members WHERE token = ?", (token,)).fetchone() if token else None
        if not row:
            raise ApiError(401, "Please sign in again.")
        return row

    # ----- verbs -----
    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def do_DELETE(self):
        self.dispatch("DELETE")

    def dispatch(self, method):
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            try:
                body = self.read_json() if method in ("POST", "PUT") else {}
                with closing(db()) as conn:
                    status, data = self.route(conn, method, path, body)
                    conn.commit()
                self.send_json(status, data)
            except ApiError as e:
                self.send_json(e.status, {"error": e.message})
            except Exception as e:  # noqa: BLE001
                self.log_error("Unhandled error: %r", e)
                self.send_json(500, {"error": "Something went wrong on the server."})
        elif method == "GET":
            self.serve_static(path)
        else:
            self.send_json(405, {"error": "Method not allowed."})

    # ----- API routes -----
    def route(self, conn, method, path, body):
        if method == "POST" and path == "/api/rooms":
            name = clean(body.get("name"), "Name", 1, 30)
            code = new_code(conn)
            conn.execute("INSERT INTO rooms (code, created_at) VALUES (?, ?)", (code, now()))
            room_id = conn.execute("SELECT id FROM rooms WHERE code = ?", (code,)).fetchone()[0]
            token = secrets.token_urlsafe(24)
            conn.execute("INSERT INTO members (room_id, name, token, created_at) VALUES (?, ?, ?, ?)",
                         (room_id, name, token, now()))
            return 201, {"token": token, "code": code}

        if method == "POST" and path == "/api/join":
            name = clean(body.get("name"), "Name", 1, 30)
            code = re.sub(r"[^A-Za-z0-9]", "", str(body.get("code", ""))).upper()
            room = conn.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()
            if not room:
                raise ApiError(404, "We could not find that code. Check it and try again.")
            members = conn.execute("SELECT * FROM members WHERE room_id = ? ORDER BY id", (room["id"],)).fetchall()
            for m in members:  # signing back in on another device
                if m["name"].lower() == name.lower():
                    return 200, {"token": m["token"], "code": code}
            if len(members) >= 2:
                raise ApiError(409, "This room already has two people.")
            token = secrets.token_urlsafe(24)
            conn.execute("INSERT INTO members (room_id, name, token, created_at) VALUES (?, ?, ?, ?)",
                         (room["id"], name, token, now()))
            return 201, {"token": token, "code": code}

        me = self.current_member(conn)

        if method == "GET" and path == "/api/state":
            return 200, build_state(conn, me)

        if method == "POST" and path == "/api/items":
            text = clean(body.get("text"), "Dream", 2, 120)
            category = body.get("category")
            if category not in CATEGORIES:
                raise ApiError(400, "Pick a category.")
            count = conn.execute("SELECT COUNT(*) FROM items WHERE member_id = ?", (me["id"],)).fetchone()[0]
            if count >= MAX_ITEMS:
                raise ApiError(400, f"Lists can hold up to {MAX_ITEMS} dreams.")
            dup = conn.execute("SELECT 1 FROM items WHERE member_id = ? AND lower(text) = lower(?)",
                               (me["id"], text)).fetchone()
            if dup:
                raise ApiError(409, "That is already on your list.")
            cur = conn.execute("INSERT INTO items (member_id, text, category, created_at) VALUES (?, ?, ?, ?)",
                               (me["id"], text, category, now()))
            return 201, {"id": cur.lastrowid}

        m = re.fullmatch(r"/api/items/(\d+)", path)
        if method == "DELETE" and m:
            item_id = int(m.group(1))
            row = conn.execute("SELECT * FROM items WHERE id = ? AND member_id = ?", (item_id, me["id"])).fetchone()
            if not row:
                raise ApiError(404, "Dream not found.")
            conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
            return 200, {"ok": True}

        if method == "POST" and path == "/api/plans":
            partner = get_partner(conn, me)
            if not partner:
                raise ApiError(400, "Your partner has not joined yet.")
            try:
                mine_id, theirs_id = int(body.get("mine_id")), int(body.get("theirs_id"))
            except (TypeError, ValueError):
                raise ApiError(400, "Pick a match.")
            a = conn.execute("SELECT * FROM items WHERE id = ? AND member_id = ?", (mine_id, me["id"])).fetchone()
            b = conn.execute("SELECT * FROM items WHERE id = ? AND member_id = ?", (theirs_id, partner["id"])).fetchone()
            if not a or not b:
                raise ApiError(404, "Match not found.")
            existing = conn.execute(
                "SELECT * FROM plans WHERE (item_a = ? AND item_b = ?) OR (item_a = ? AND item_b = ?)",
                (a["id"], b["id"], b["id"], a["id"])).fetchone()
            if existing:
                return 200, plan_full(conn, me, existing)
            if similarity(a["text"], b["text"]) < MATCH_MIN:
                raise ApiError(400, "Those two dreams do not match.")
            first = a if a["id"] < b["id"] else b
            title = first["text"]
            category = first["category"]
            steps = [{"text": t, "done": False} for t in PLAN_TEMPLATES.get(category, PLAN_TEMPLATES["Just for Fun"])]
            target = (date.today() + timedelta(days=90)).isoformat()
            cur = conn.execute(
                "INSERT INTO plans (room_id, item_a, item_b, title, category, target_date, steps, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (me["room_id"], a["id"], b["id"], title, category, target, json.dumps(steps), now()))
            row = conn.execute("SELECT * FROM plans WHERE id = ?", (cur.lastrowid,)).fetchone()
            return 201, plan_full(conn, me, row)

        m = re.fullmatch(r"/api/plans/(\d+)", path)
        if m:
            row = conn.execute("SELECT * FROM plans WHERE id = ? AND room_id = ?",
                               (int(m.group(1)), me["room_id"])).fetchone()
            if not row:
                raise ApiError(404, "Plan not found.")
            if method == "GET":
                return 200, plan_full(conn, me, row)
            if method == "PUT":
                steps = clean_steps(body.get("steps"))
                target = body.get("target_date") or None
                if target:
                    try:
                        date.fromisoformat(target)
                    except (TypeError, ValueError):
                        raise ApiError(400, "That date is not valid.")
                budget = body.get("budget")
                if budget in ("", None):
                    budget = None
                else:
                    try:
                        budget = int(budget)
                    except (TypeError, ValueError):
                        raise ApiError(400, "Budget must be a whole number.")
                    if budget < 0 or budget > 100_000_000:
                        raise ApiError(400, "Budget is out of range.")
                notes = body.get("notes", "")
                if not isinstance(notes, str) or len(notes) > 1000:
                    raise ApiError(400, "Notes can be up to 1000 characters.")
                all_done = bool(steps) and all(s["done"] for s in steps)
                completed = (row["completed_at"] or now()) if all_done else None
                conn.execute(
                    "UPDATE plans SET steps = ?, target_date = ?, budget = ?, notes = ?, completed_at = ? WHERE id = ?",
                    (json.dumps(steps), target, budget, notes.strip(), completed, row["id"]))
                row = conn.execute("SELECT * FROM plans WHERE id = ?", (row["id"],)).fetchone()
                return 200, plan_full(conn, me, row)

        raise ApiError(404, "Not found.")

    # ----- static files -----
    def serve_static(self, path):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        full = os.path.normpath(os.path.join(STATIC, rel))
        if not full.startswith(STATIC + os.sep) or not os.path.isfile(full):
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Not found")
            return
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        self.end_headers()
        self.wfile.write(data)


def main():
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Overlap is running at http://{'localhost' if HOST == '127.0.0.1' else HOST}:{PORT}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
