import csv
import hmac
import io
import json
import os
import re
import time
import unicodedata
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlparse

import bcrypt
import jwt
import firebase_admin
from firebase_admin import credentials, firestore
from flask import Flask, Response, jsonify, redirect, request, send_from_directory
from google.api_core.exceptions import AlreadyExists
from google.cloud.firestore_v1.base_query import FieldFilter
from werkzeug.exceptions import BadRequest, HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

# ── Settings ──────────────────────────────────────────────────────────────────
FORCE_HTTPS  = os.environ.get("FORCE_HTTPS") == "1"
BEHIND_PROXY = os.environ.get("BEHIND_PROXY") == "1"
APP_PASSWORD = os.environ.get("APP_PASSWORD")
JWT_SECRET   = os.environ.get("JWT_SECRET", "change-me-in-production-use-a-long-random-string")
JWT_EXP_H    = 72
MAX_ROWS, MAX_COUNT = 200, 100000

app = Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
if BEHIND_PROXY:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)


def load_credentials():
    raw = os.environ.get("FIREBASE_KEY_JSON")
    if raw:
        return credentials.Certificate(json.loads(raw))
    return credentials.Certificate(os.environ.get("FIREBASE_KEY_PATH", "serviceAccountKey.json"))


firebase_admin.initialize_app(load_credentials())
db = firestore.client()

# ── Collections ────────────────────────────────────────────────────────────────
PLACES     = {"Vasathi": ("vasathi", "V-", 3), "Shakha": ("shakha", "S-", 3)}
BY_LETTER  = {"V": "Vasathi", "S": "Shakha"}
SANKYA     = ("sankya",  "SA-", 4)
USER_COLL  = "users"    # regular users  — U-<millis>
ADMIN_COLL = "admins"   # admin accounts — A-001, A-002 …
PID_RE     = re.compile(r"^[VS]-[0-9]{3,6}$")
DATE_RE    = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
PHONE_RE   = re.compile(r"^\+?[0-9]{7,15}$")

# ── Rate limiter ───────────────────────────────────────────────────────────────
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
        return Response("Password required", 401,
                        {"WWW-Authenticate": 'Basic realm="Attendance", charset="UTF-8"'})
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("Origin")
        if origin and urlparse(origin).netloc != request.host:
            return jsonify(error="Blocked"), 403
        if rate_limited():
            return jsonify(error="Too many requests. Wait a minute and try again."), 429

@app.after_request
def headers(resp):
    h = resp.headers
    h["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'none'; "
        "form-action 'self'"
    )
    h["X-Content-Type-Options"]  = "nosniff"
    h["X-Frame-Options"]         = "DENY"
    h["Referrer-Policy"]         = "no-referrer"
    h["Permissions-Policy"]      = "geolocation=(), camera=(), microphone=()"
    if request.path.startswith("/api/"):
        h["Cache-Control"] = "no-store"
    if request.is_secure:
        h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return resp

@app.errorhandler(Exception)
def fail(e):
    if isinstance(e, HTTPException):
        return jsonify(error=e.description), e.code
    app.logger.exception("Unhandled error")
    return jsonify(error="Server error. Try again."), 500

# ── Generic helpers ────────────────────────────────────────────────────────────
def body():
    data = request.get_json(silent=True)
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
    nums = []
    for d in docs:
        try:
            nums.append(int(d.id.split("-")[1]))
        except (IndexError, ValueError):
            pass
    n = max(nums) + 1 if nums else 1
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

# ── Auth helpers ───────────────────────────────────────────────────────────────
def hash_pw(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt(rounds=12)).decode()

def check_pw(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode(), hashed.encode())
    except Exception:
        return False

def make_token(uid: str, username: str, role: str = "user") -> str:
    return jwt.encode({
        "sub":  uid,
        "usr":  username,
        "role": role,            # "user" | "admin"
        "exp":  datetime.now(timezone.utc) + timedelta(hours=JWT_EXP_H),
        "iat":  datetime.now(timezone.utc),
    }, JWT_SECRET, algorithm="HS256")

def decode_token(token: str):
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None

def get_token():
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    return request.cookies.get("swarajya_token")

def _set_token_cookie(resp, token):
    resp.set_cookie("swarajya_token", token, max_age=JWT_EXP_H * 3600,
                    httponly=True, samesite="Lax", secure=FORCE_HTTPS)

def require_auth(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        token = get_token()
        if not token:
            return jsonify(error="Login required", code="NO_TOKEN"), 401
        payload = decode_token(token)
        if not payload:
            return jsonify(error="Session expired. Please log in again.", code="EXPIRED"), 401
        request.user = payload
        return f(*args, **kwargs)
    return wrapper

def require_admin(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        token = get_token()
        if not token:
            return jsonify(error="Login required", code="NO_TOKEN"), 401
        payload = decode_token(token)
        if not payload:
            return jsonify(error="Session expired.", code="EXPIRED"), 401
        if payload.get("role") != "admin":
            return jsonify(error="Admin access required", code="FORBIDDEN"), 403
        request.user = payload
        return f(*args, **kwargs)
    return wrapper

# ── Pages ──────────────────────────────────────────────────────────────────────
@app.get("/")
def home():
    return send_from_directory("static", "index.html")

@app.get("/login")
def login_page():
    return send_from_directory("static", "login.html")

@app.get("/signup")
def signup_page():
    return send_from_directory("static", "signup.html")

@app.get("/admin")
def admin_page():
    return send_from_directory("static", "admin.html")

@app.get("/admin-dashboard")
def admin_dashboard_page():
    return send_from_directory("static", "admin-dashboard.html")

@app.get("/records")
def records_page():
    return send_from_directory("static", "records.html")

@app.get("/ping")
def ping():
    return jsonify(ok=True)

# ── Auth API ───────────────────────────────────────────────────────────────────
@app.post("/api/auth/signup")
def api_signup():
    data     = body()
    name     = clean_name(data.get("name"))
    phone    = str(data.get("phone", "")).strip()
    username = str(data.get("username", "")).strip().lower()
    password = str(data.get("password", ""))

    errors = []
    if not name:
        errors.append("Name must be 1–60 characters")
    if not PHONE_RE.match(phone):
        errors.append("Enter a valid phone number (7–15 digits)")
    if not re.fullmatch(r"[a-z0-9_]{3,30}", username):
        errors.append("Username: 3–30 chars, letters/numbers/underscore only")
    if len(password) < 8:
        errors.append("Password must be at least 8 characters")
    if errors:
        return jsonify(error=". ".join(errors)), 400

    # Duplicate check across both collections
    for coll in (USER_COLL, ADMIN_COLL):
        if any(True for _ in db.collection(coll).where(
                filter=FieldFilter("username", "==", username)).limit(1).stream()):
            return jsonify(error="Username already taken"), 409

    uid = f"U-{int(time.time()*1000)}"
    db.collection(USER_COLL).document(uid).set({
        "uid": uid, "name": name, "phone": phone,
        "username": username, "password": hash_pw(password),
        "role": "user", "created_at": datetime.now(timezone.utc),
    })
    token = make_token(uid, username, "user")
    resp  = jsonify(ok=True, username=username, name=name, role="user")
    _set_token_cookie(resp, token)
    return resp, 201


@app.post("/api/auth/login")
def api_login():
    data     = body()
    username = str(data.get("username", "")).strip().lower()
    password = str(data.get("password", ""))
    if not username or not password:
        return jsonify(error="Enter username and password"), 400

    # Try users first, then admins
    for coll, role in ((USER_COLL, "user"), (ADMIN_COLL, "admin")):
        docs = list(db.collection(coll).where(
            filter=FieldFilter("username", "==", username)).limit(1).stream())
        if docs and check_pw(password, docs[0].to_dict().get("password", "")):
            u     = docs[0].to_dict()
            token = make_token(u["uid"], u["username"], role)
            resp  = jsonify(ok=True, username=u["username"],
                            name=u.get("name", ""), role=role)
            _set_token_cookie(resp, token)
            return resp

    return jsonify(error="Incorrect username or password"), 401


@app.post("/api/auth/logout")
def api_logout():
    resp = jsonify(ok=True)
    resp.delete_cookie("swarajya_token")
    return resp


@app.get("/api/auth/me")
def api_me():
    token = get_token()
    if not token:
        return jsonify(error="Not logged in", code="NO_TOKEN"), 401
    p = decode_token(token)
    if not p:
        return jsonify(error="Session expired", code="EXPIRED"), 401
    return jsonify(username=p["usr"], uid=p["sub"], role=p.get("role", "user"))


# ── Admin management API ───────────────────────────────────────────────────────
@app.post("/api/admin/create-user")
@require_admin
def admin_create_user():
    """Admin creates a new regular user."""
    data     = body()
    name     = clean_name(data.get("name"))
    phone    = str(data.get("phone", "")).strip()
    username = str(data.get("username", "")).strip().lower()
    password = str(data.get("password", ""))

    errors = []
    if not name:        errors.append("Name required")
    if not PHONE_RE.match(phone): errors.append("Invalid phone")
    if not re.fullmatch(r"[a-z0-9_]{3,30}", username): errors.append("Invalid username")
    if len(password) < 8: errors.append("Password min 8 chars")
    if errors:
        return jsonify(error=". ".join(errors)), 400

    for coll in (USER_COLL, ADMIN_COLL):
        if any(True for _ in db.collection(coll).where(
                filter=FieldFilter("username", "==", username)).limit(1).stream()):
            return jsonify(error="Username already taken"), 409

    uid = f"U-{int(time.time()*1000)}"
    db.collection(USER_COLL).document(uid).set({
        "uid": uid, "name": name, "phone": phone,
        "username": username, "password": hash_pw(password),
        "role": "user",
        "created_by": request.user.get("usr"),
        "created_at": datetime.now(timezone.utc),
    })
    return jsonify(ok=True, uid=uid, username=username, name=name), 201


@app.get("/api/admin/users")
@require_admin
def admin_list_users():
    users = []
    for d in db.collection(USER_COLL).stream():
        u = d.to_dict()
        users.append({
            "uid":        u.get("uid", d.id),
            "name":       u.get("name", ""),
            "username":   u.get("username", ""),
            "phone":      u.get("phone", ""),
            "created_by": u.get("created_by", ""),
            "created_at": u.get("created_at").isoformat() if u.get("created_at") else "",
        })
    users.sort(key=lambda x: x["created_at"], reverse=True)
    return jsonify(users)


@app.delete("/api/admin/users/<uid>")
@require_admin
def admin_delete_user(uid):
    # Prevent admin from deleting themselves
    if uid == request.user.get("sub"):
        return jsonify(error="Cannot delete your own account"), 400
    db.collection(USER_COLL).document(uid).delete()
    return jsonify(ok=True)


# ── Places API ─────────────────────────────────────────────────────────────────
@app.get("/api/places")
def list_places():
    items = []
    for kind, (coll, _, _) in PLACES.items():
        for d in db.collection(coll).stream():
            items.append({"id": d.id, "name": d.to_dict().get("name", ""), "type": kind})
    items.sort(key=lambda p: p["name"].lower())
    return jsonify(items)


@app.post("/api/places")
@require_auth
def add_place():
    data = body()
    name, kind = clean_name(data.get("name")), data.get("type")
    if not name or kind not in PLACES:
        return jsonify(error="Enter a name and choose Shakha or Vasathi"), 400
    coll = PLACES[kind][0]
    if any(d.to_dict().get("name", "").lower() == name.lower()
           for d in db.collection(coll).stream()):
        return jsonify(error=f"{name} already exists in {kind}"), 400
    pid = create_with_id(PLACES[kind], {"name": name})
    return jsonify(id=pid, name=name, type=kind), 201


@app.delete("/api/places/<pid>")
@require_auth
def delete_place(pid):
    kind, ref = place_ref(pid)
    if not ref:
        return jsonify(error="Invalid ID"), 400
    ref.delete()
    return jsonify(ok=True)


# ── Attendance API ─────────────────────────────────────────────────────────────
@app.post("/api/attendance")
@require_auth
def save_attendance():
    data = body()
    # Who submitted?
    submitted_by      = request.user.get("usr", "unknown")
    submitted_by_uid  = request.user.get("sub", "")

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
            entries.append({"place_id": pid, "name": snap.to_dict().get("name", ""),
                            "type": kind, "taruna": t, "balaka": b, "total": t + b})
    except ValueError as ex:
        return jsonify(error=str(ex)), 400

    tt = sum(e["taruna"] for e in entries)
    tb = sum(e["balaka"]  for e in entries)
    sid = create_with_id(SANKYA, {
        "date": date.strftime("%Y-%m-%d"), "day": date.strftime("%A"),
        "entries": entries,
        "total_taruna": tt, "total_balaka": tb, "grand_total": tt + tb,
        "submitted_by":     submitted_by,
        "submitted_by_uid": submitted_by_uid,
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
        out.append({"id": d.id,
                    "saved_at":       created.isoformat() if created else None,
                    "submitted_by":   x.pop("submitted_by", ""),
                    **x})
    out.sort(key=lambda r: r["saved_at"] or "", reverse=True)
    return jsonify(out)


@app.get("/api/attendance/csv")
def history_csv():
    """Download all attendance as a CSV file."""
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
        q = q.order_by("date", direction=firestore.Query.DESCENDING).limit(2000)
    else:
        q = q.order_by("created_at", direction=firestore.Query.DESCENDING).limit(2000)

    rows = []
    for d in q.stream():
        x = d.to_dict()
        created = x.get("created_at")
        saved_str = created.strftime("%d-%m-%Y %H:%M") if created else ""
        base = {
            "Record ID":     d.id,
            "Date":          x.get("date", ""),
            "Day":           x.get("day", ""),
            "Submitted By":  x.get("submitted_by", ""),
            "Saved At":      saved_str,
            "Total Taruna":  x.get("total_taruna", 0),
            "Total Balaka":  x.get("total_balaka", 0),
            "Grand Total":   x.get("grand_total", 0),
        }
        for entry in x.get("entries", []):
            rows.append({**base,
                "Place":   entry.get("name", ""),
                "Type":    entry.get("type", ""),
                "Taruna":  entry.get("taruna", 0),
                "Balaka":  entry.get("balaka", 0),
                "Total":   entry.get("total", 0),
            })
        if not x.get("entries"):
            rows.append({**base,
                "Place": "", "Type": "", "Taruna": "", "Balaka": "", "Total": ""})

    rows.sort(key=lambda r: r["Date"], reverse=True)

    output = io.StringIO()
    fieldnames = ["Record ID","Date","Day","Submitted By","Saved At",
                  "Place","Type","Taruna","Balaka","Total",
                  "Total Taruna","Total Balaka","Grand Total"]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)

    fname = "swarajya_attendance.csv"
    if frm or to:
        fname = f"swarajya_{frm or 'start'}_to_{to or 'end'}.csv"

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'}
    )


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=5001,
            debug=os.environ.get("FLASK_DEBUG") == "1")
