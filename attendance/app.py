import hmac
import json
import os
import re
import time
import unicodedata
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import firebase_admin
from firebase_admin import credentials, firestore
from flask import Flask, Response, jsonify, redirect, request, send_from_directory
from google.api_core.exceptions import AlreadyExists
from google.cloud.firestore_v1.base_query import FieldFilter
from werkzeug.exceptions import BadRequest, HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

# ---------------- Settings (all from environment, nothing secret in code) ----------------
FORCE_HTTPS = os.environ.get("FORCE_HTTPS") == "1"        # redirect http -> https (set on your server)
BEHIND_PROXY = os.environ.get("BEHIND_PROXY") == "1"      # true on Render/Railway/Nginx etc.
APP_PASSWORD = os.environ.get("APP_PASSWORD")             # optional: browser password prompt (not a login page)
MAX_ROWS, MAX_COUNT = 200, 100000

app = Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024              # reject big requests
if BEHIND_PROXY:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)


def load_credentials():
    raw = os.environ.get("FIREBASE_KEY_JSON")             # best for hosting: key stored as a secret
    if raw:
        return credentials.Certificate(json.loads(raw))
    return credentials.Certificate(os.environ.get("FIREBASE_KEY_PATH", "serviceAccountKey.json"))


firebase_admin.initialize_app(load_credentials())
db = firestore.client()

# Collections and ID formats: V-001 (vasathi), S-001 (shakha), SA-0001 (sankya)
PLACES = {"Vasathi": ("vasathi", "V-", 3), "Shakha": ("shakha", "S-", 3)}
BY_LETTER = {"V": "Vasathi", "S": "Shakha"}
SANKYA = ("sankya", "SA-", 4)
PID_RE = re.compile(r"^[VS]-[0-9]{3,6}$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


# ---------------- Protection for every request ----------------
HITS = defaultdict(deque)


def rate_limited(limit=40, window=60):
    now, q = time.time(), HITS[request.remote_addr or "?"]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return True
    q.append(now)
    return False


def password_ok():
    a = request.authorization
    return bool(a and hmac.compare_digest((a.password or "").encode(), APP_PASSWORD.encode()))


@app.before_request
def guard():
    if FORCE_HTTPS and not request.is_secure:
        return redirect(request.url.replace("http://", "https://", 1), code=301)
    if APP_PASSWORD and not password_ok():
        return Response("Password required", 401, {"WWW-Authenticate": 'Basic realm="Attendance", charset="UTF-8"'})
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("Origin")
        if origin and urlparse(origin).netloc != request.host:   # blocks other websites posting to us
            return jsonify(error="Blocked"), 403
        if rate_limited():
            return jsonify(error="Too many requests. Wait a minute and try again."), 429


@app.after_request
def headers(resp):
    h = resp.headers
    h["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                                    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "no-referrer"
    h["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    if request.path.startswith("/api/"):
        h["Cache-Control"] = "no-store"
    if request.is_secure:
        h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return resp


@app.errorhandler(Exception)
def fail(e):
    if isinstance(e, HTTPException):
        return jsonify(error=e.description), e.code
    app.logger.exception("Unhandled error")                   # details stay in the server log only
    return jsonify(error="Server error. Try again."), 500


# ---------------- Helpers ----------------
def body():
    data = request.get_json(silent=True)                      # needs Content-Type: application/json
    if not isinstance(data, dict):
        raise BadRequest("Send valid JSON data")
    return data


def clean_name(v):
    if not isinstance(v, str):
        return None
    v = " ".join(v.split())
    if not 1 <= len(v) <= 60:
        return None
    if any(unicodedata.category(c).startswith("C") or c in '<>"`\\' for c in v):
        return None
    return v


def count(v):
    """Whole number, 0 to MAX_COUNT. Empty counts as 0."""
    if v in (None, ""):
        return 0
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        raise ValueError("Enter whole numbers only")
    if isinstance(v, str):
        if not re.fullmatch(r"[0-9]{1,6}", v):
            raise ValueError("Enter whole numbers only, no minus sign")
        v = int(v)
    if v < 0:
        raise ValueError("Numbers cannot be negative")
    if v > MAX_COUNT:
        raise ValueError("Number is too large")
    return v


def next_id(coll, prefix, width):
    docs = list(db.collection(coll).stream())
    if docs:
        nums = []
        for d in docs:
            try:
                nums.append(int(d.id.split("-")[1]))
            except (IndexError, ValueError):
                pass
        n = max(nums) + 1 if nums else 1
    else:
        n = 1
    return f"{prefix}{n:0{width}d}"


def create_with_id(spec, data):
    coll, prefix, width = spec
    for _ in range(5):
        did = next_id(coll, prefix, width)
        try:
            db.collection(coll).document(did).create(data)
            return did
        except AlreadyExists:
            continue
    raise RuntimeError("Could not create a new ID")


def place_ref(pid):
    if not isinstance(pid, str) or not PID_RE.match(pid):
        return None, None
    kind = BY_LETTER[pid[0]]
    return kind, db.collection(PLACES[kind][0]).document(pid)


# ---------------- Pages ----------------
@app.get("/")
def home():
    return send_from_directory("static", "index.html")


@app.get("/admin")
def admin():
    return send_from_directory("static", "admin.html")


@app.get("/records")
def records():
    return send_from_directory("static", "records.html")


@app.get("/ping")
def ping():
    """Keep-alive endpoint — called every 3 min by the frontend so Render free tier never idles."""
    return jsonify(ok=True)


# ---------------- Vasathi and Shakha lists ----------------
@app.get("/api/places")
def list_places():
    items = []
    for kind, (coll, _, _) in PLACES.items():
        for d in db.collection(coll).stream():
            items.append({"id": d.id, "name": d.to_dict().get("name", ""), "type": kind})
    items.sort(key=lambda p: p["name"].lower())
    return jsonify(items)


@app.post("/api/places")
def add_place():
    data = body()
    name, kind = clean_name(data.get("name")), data.get("type")
    if not name or kind not in PLACES:
        return jsonify(error="Enter a name (up to 60 letters, no < > \" ` \\) and choose Shakha or Vasathi"), 400
    coll = PLACES[kind][0]
    if any(d.to_dict().get("name", "").lower() == name.lower() for d in db.collection(coll).stream()):
        return jsonify(error=f"{name} already exists in {kind}"), 400
    pid = create_with_id(PLACES[kind], {"name": name})
    return jsonify(id=pid, name=name, type=kind), 201


@app.delete("/api/places/<pid>")
def delete_place(pid):
    kind, ref = place_ref(pid)
    if not ref:
        return jsonify(error="Invalid ID"), 400
    ref.delete()
    return jsonify(ok=True)


# ---------------- Sankya (attendance) ----------------
@app.post("/api/attendance")
def save_attendance():
    data = body()
    try:
        date = datetime.strptime(str(data.get("date", "")), "%Y-%m-%d")
        if date.year < 2020 or date > datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=1):
            raise ValueError("Date is not valid")
        raw = data.get("entries")
        if not isinstance(raw, list) or not raw:
            raise ValueError("Add at least one Shakha/Vasathi")
        if len(raw) > MAX_ROWS:
            raise ValueError("Too many rows")
        entries, seen = [], set()
        for e in raw:
            if not isinstance(e, dict):
                raise ValueError("Invalid row")
            pid = e.get("place_id")
            kind, ref = place_ref(pid)
            if not ref or pid in seen:
                raise ValueError("Each Shakha/Vasathi can be added only once")
            seen.add(pid)
            snap = ref.get()
            if not snap.exists:
                raise ValueError("Selected Shakha/Vasathi not found")
            t, b = count(e.get("taruna")), count(e.get("balaka"))
            entries.append({"place_id": pid, "name": snap.to_dict().get("name", ""), "type": kind,
                            "taruna": t, "balaka": b, "total": t + b})
    except ValueError as ex:
        return jsonify(error=str(ex)), 400

    tt, tb = sum(e["taruna"] for e in entries), sum(e["balaka"] for e in entries)
    sid = create_with_id(SANKYA, {
        "date": date.strftime("%Y-%m-%d"), "day": date.strftime("%A"), "entries": entries,
        "total_taruna": tt, "total_balaka": tb, "grand_total": tt + tb,
        "created_at": datetime.now(timezone.utc),
    })
    return jsonify(id=sid), 201


@app.get("/api/attendance")
def history():
    frm, to = request.args.get("from"), request.args.get("to")
    q = db.collection(SANKYA[0])
    if frm or to:
        for v in (frm, to):
            if v and not DATE_RE.match(v):
                return jsonify(error="Invalid date"), 400
        if frm:
            q = q.where(filter=FieldFilter("date", ">=", frm))
        if to:
            q = q.where(filter=FieldFilter("date", "<=", to))
        q = q.order_by("date", direction=firestore.Query.DESCENDING).limit(200)
    else:
        q = q.order_by("created_at", direction=firestore.Query.DESCENDING).limit(50)
    out = []
    for d in q.stream():
        x = d.to_dict()
        created = x.pop("created_at", None)
        out.append({"id": d.id, "saved_at": created.isoformat() if created else None, **x})
    out.sort(key=lambda r: r["saved_at"] or "", reverse=True)
    return jsonify(out)


if __name__ == "__main__":
    # Local use only. On a server run:  gunicorn app:app
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")
