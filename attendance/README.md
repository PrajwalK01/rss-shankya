# Attendance website (Sankya, Vasathi / Shakha dashboard, Saved records)

Pages: `/` Sankya entry   `/admin` Vasathi and Shakha dashboard   `/records` Saved Sankya records

## Run on your computer (easiest: Windows double-click run.bat, Mac/Linux run./run.sh)
1. Firebase console -> Firestore Database -> Create database.
2. Project settings -> Service accounts -> Generate new private key. Save as `serviceAccountKey.json` next to `app.py`.
3. `pip install -r requirements.txt` then `python app.py`, open http://localhost:5000
4. Open /admin and add your Vasathi and Shakha names first.

## Put it online safely (checklist)
- Host with HTTPS (Render, Railway, Fly, etc.). Run with `gunicorn app:app` (see Procfile).
- Set environment variables from `.env.example`: FIREBASE_KEY_JSON (secret), FORCE_HTTPS=1, BEHIND_PROXY=1.
- Firebase console -> Firestore -> Rules: paste `firestore.rules` and publish (blocks direct browser access).
- Optional: set APP_PASSWORD so only people with the password can open any page.
- Never upload serviceAccountKey.json to GitHub (.gitignore already blocks it). If it ever leaks, delete that key in Firebase and make a new one.
- Run `pip install pip-audit && pip-audit` now and then to check libraries.
