/* ═══════════════════════════════════════════════════════
   auth.js — shared session logic
   Uses _$ internally to avoid conflicting with page scripts
════════════════════════════════════════════════════════ */
const _$ = s => document.querySelector(s);

async function authFetch(url, opt = {}) {
  const r = await fetch(url, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(opt.headers || {}) },
    ...opt,
  });
  const data = await r.json().catch(() => ({}));
  return { ok: r.ok, status: r.status, data };
}

window.AUTH = { user: null };

async function fetchMe() {
  const { ok, data } = await authFetch("/api/auth/me");
  if (ok) { window.AUTH.user = data; return data; }
  window.AUTH.user = null;
  return null;
}

/* ── initAuth ──────────────────────────────────────────
   modes:
     "public"     — anyone, nav updated
     "private"    — redirect /login if not logged in
     "admin-only" — redirect /login if not admin
     "guest"      — redirect away if already logged in
─────────────────────────────────────────────────────── */
async function initAuth(mode = "public") {
  const user = await fetchMe();

  if (mode === "private" && !user) {
    window.location.replace("/login"); return;
  }
  if (mode === "admin-only") {
    if (!user) { window.location.replace("/login"); return; }
    if (user.role !== "admin") { window.location.replace("/"); return; }
  }
  if (mode === "guest" && user) {
    window.location.replace(user.role === "admin" ? "/admin-dashboard" : "/");
    return;
  }

  updateNav(user);
  return user;
}

/* ── Nav injection ─────────────────────────────────────
   Base HTML nav only has: Sankya · Records · Map
   This function injects the role-dependent links.
─────────────────────────────────────────────────────── */
function updateNav(user) {
  const nav = document.querySelector(".nav");
  if (!nav) return;

  // Remove any previously injected auth items
  nav.querySelectorAll(".nav-auth").forEach(e => e.remove());

  if (user) {
    // ── Logged-in user: inject Manage link (before Map) ──
    const manageLink = document.createElement("a");
    manageLink.className = "nav-auth nav-manage-link";
    manageLink.href = "/admin";
    manageLink.textContent = "Manage";
    if (window.location.pathname === "/admin") manageLink.classList.add("active");

    // Insert Manage before the Map link
    const mapLink = nav.querySelector(".nav-map-link");
    if (mapLink) nav.insertBefore(manageLink, mapLink);
    else nav.appendChild(manageLink);

    // ── Admin: also inject Admin Dashboard link ──
    if (user.role === "admin") {
      const adminLink = document.createElement("a");
      adminLink.className = "nav-auth nav-admin-link";
      adminLink.href = "/admin-dashboard";
      adminLink.textContent = "Admin";
      if (window.location.pathname === "/admin-dashboard") adminLink.classList.add("active");
      nav.appendChild(adminLink);
    }

    // ── Username chip ──
    const chip = document.createElement("span");
    chip.className = "nav-auth nav-user-chip";
    chip.textContent = (user.role === "admin" ? "⬡ " : "") + user.username;

    // ── Logout button ──
    const logoutBtn = document.createElement("button");
    logoutBtn.className = "nav-auth nav-logout-btn";
    logoutBtn.textContent = "Logout";
    logoutBtn.onclick = async () => {
      await authFetch("/api/auth/logout", { method: "POST" });
      window.AUTH.user = null;
      window.location.replace("/login");
    };

    nav.appendChild(chip);
    nav.appendChild(logoutBtn);

  } else {
    // ── Not logged in: Login button ──
    const loginBtn = document.createElement("a");
    loginBtn.className = "nav-auth nav-login-btn";
    loginBtn.href = "/login";
    loginBtn.textContent = "Login";
    if (window.location.pathname === "/login") loginBtn.classList.add("active");
    nav.appendChild(loginBtn);
  }
}

/* ═══════════════════════════════════════════════════════
   LOGIN PAGE
════════════════════════════════════════════════════════ */
const _loginForm = _$("#loginForm");
if (_loginForm) {
  initAuth("guest");
  _setupPwToggle("password", "pwToggle", "eyeIcon");

  _loginForm.addEventListener("submit", async e => {
    e.preventDefault();
    const btn      = _$("#loginBtn");
    const msg      = _$("#loginMsg");
    const username = _$("#username").value.trim().toLowerCase();
    const password = _$("#password").value;

    if (!username || !password)
      return _showAuthMsg(msg, "Enter username and password", "err");

    _setAuthLoading(btn, true, "Logging in…");
    const { ok, data } = await authFetch("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    _setAuthLoading(btn, false, "Login");

    if (ok) {
      _showAuthMsg(msg, `Welcome back, ${data.name || data.username}!`, "ok");
      setTimeout(() => {
        window.location.replace(data.role === "admin" ? "/admin-dashboard" : "/");
      }, 700);
    } else {
      _showAuthMsg(msg, data.error || "Login failed", "err");
    }
  });
}

/* ═══════════════════════════════════════════════════════
   SIGNUP PAGE
════════════════════════════════════════════════════════ */
const _signupForm = _$("#signupForm");
if (_signupForm) {
  initAuth("guest");
  _setupPwToggle("password", "pwToggle", "eyeIcon");

  const _pwInput     = _$("#password");
  const _strengthBar = _$("#strengthBar");
  const _strengthLbl = _$("#strengthLabel");

  if (_pwInput && _strengthBar) {
    _pwInput.addEventListener("input", () => {
      const v      = _pwInput.value;
      const score  = _pwStrength(v);
      const labels = ["", "Weak", "Fair", "Good", "Strong"];
      const colors = ["", "#ff4040", "#ff9000", "#f0c040", "#25D366"];
      _strengthBar.style.width      = `${score * 25}%`;
      _strengthBar.style.background = colors[score] || "transparent";
      if (_strengthLbl) _strengthLbl.textContent = v.length ? labels[score] : "";
    });
  }

  _signupForm.addEventListener("submit", async e => {
    e.preventDefault();
    const btn      = _$("#signupBtn");
    const msg      = _$("#signupMsg");
    const name     = _$("#name").value.trim();
    const phone    = _$("#phone").value.trim();
    const username = _$("#username").value.trim().toLowerCase();
    const password = _$("#password").value;

    if (!name)
      return _showAuthMsg(msg, "Enter your full name", "err");
    if (!/^\+?[0-9]{7,15}$/.test(phone))
      return _showAuthMsg(msg, "Enter a valid phone number", "err");
    if (!/^[a-z0-9_]{3,30}$/.test(username))
      return _showAuthMsg(msg, "Username: 3–30 chars, letters/numbers/underscore only", "err");
    if (password.length < 8)
      return _showAuthMsg(msg, "Password must be at least 8 characters", "err");

    _setAuthLoading(btn, true, "Creating account…");
    const { ok, data } = await authFetch("/api/auth/signup", {
      method: "POST",
      body: JSON.stringify({ name, phone, username, password }),
    });
    _setAuthLoading(btn, false, "Create Account");

    if (ok) {
      _showAuthMsg(msg, `Account created! Welcome, ${data.name}`, "ok");
      setTimeout(() => window.location.replace("/"), 900);
    } else {
      _showAuthMsg(msg, data.error || "Signup failed", "err");
    }
  });
}

/* ═══════════════════════════════════════════════════════
   ALL OTHER PAGES
════════════════════════════════════════════════════════ */
if (!_loginForm && !_signupForm) {
  const path = window.location.pathname;
  if      (path === "/admin-dashboard") initAuth("admin-only");
  else if (path === "/admin")           initAuth("private");
  else                                  initAuth("public");
}

/* ═══════════════════════════════════════════════════════
   UTILS  (prefixed to avoid global name collisions)
════════════════════════════════════════════════════════ */
function _showAuthMsg(el, text, type) {
  if (!el) return;
  el.textContent = text;
  el.className   = "auth-msg " + type;
}
function _setAuthLoading(btn, loading, label) {
  if (!btn) return;
  btn.disabled      = loading;
  btn.textContent   = label;
  btn.style.opacity = loading ? ".65" : "";
}
function _setupPwToggle(inputId, btnId, iconId) {
  const inp  = _$(`#${inputId}`);
  const btn  = _$(`#${btnId}`);
  const icon = _$(`#${iconId}`);
  if (!inp || !btn) return;
  btn.addEventListener("click", () => {
    const show = inp.type === "password";
    inp.type = show ? "text" : "password";
    if (icon) icon.innerHTML = show ? "&#128064;" : "&#128065;";
  });
}
function _pwStrength(pw) {
  if (!pw) return 0;
  let s = 0;
  if (pw.length >= 8)  s++;
  if (pw.length >= 12) s++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
  if (/[0-9]/.test(pw) && /[^A-Za-z0-9]/.test(pw)) s++;
  return Math.min(s, 4);
}
