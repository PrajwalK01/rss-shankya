"""
Run once to create the first admin account.
Usage:  python create_admin.py
"""
import json, os, time
import bcrypt
import firebase_admin
from firebase_admin import credentials, firestore
from datetime import datetime, timezone

def load_credentials():
    raw = os.environ.get("FIREBASE_KEY_JSON")
    if raw:
        return credentials.Certificate(json.loads(raw))
    return credentials.Certificate(os.environ.get("FIREBASE_KEY_PATH", "serviceAccountKey.json"))

firebase_admin.initialize_app(load_credentials())
db = firestore.client()

print("=== Create First Admin ===")
name     = input("Full name   : ").strip()
phone    = input("Phone       : ").strip()
username = input("Username    : ").strip().lower()
password = input("Password    : ").strip()

if len(password) < 8:
    print("ERROR: Password must be at least 8 characters.")
    exit(1)

# Check duplicate
existing = list(db.collection("admins").where("username", "==", username).limit(1).stream())
if existing:
    print(f"ERROR: Admin username '{username}' already exists.")
    exit(1)

uid = f"A-{int(time.time()*1000)}"
hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()

db.collection("admins").document(uid).set({
    "uid":        uid,
    "name":       name,
    "phone":      phone,
    "username":   username,
    "password":   hashed,
    "role":       "admin",
    "created_at": datetime.now(timezone.utc),
})

print(f"\n✓ Admin created successfully!")
print(f"  ID       : {uid}")
print(f"  Username : {username}")
print(f"  Login at : /login")
