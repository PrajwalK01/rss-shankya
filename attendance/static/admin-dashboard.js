/* admin-dashboard.js — admin-only user management page */

async function aFetch(url, opt = {}) {
  const r = await fetch(url, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(opt.headers || {}) },
    ...opt,
  });
  const data = await r.json().catch(() => ({}));
  return { ok: r.ok, status: r.status, data };
}

function say(elId, text, ok) {
  const m = document.getElementById(elId);
  if (!m) return;
  m.textContent = text;
  m.className = "auth-msg " + (ok ? "ok" : "err");
}

/* ── Load users ── */
async function loadUsers() {
  const { ok, data } = await aFetch("/api/admin/users");
  if (!ok) {
    document.getElementById("usersList").innerHTML =
      `<div class="empty-state">${data.error || "Could not load users"}</div>`;
    return;
  }

  document.getElementById("totalUsers").textContent = data.length;

  if (!data.length) {
    document.getElementById("usersList").innerHTML =
      `<div class="empty-state">No users yet — create one above.</div>`;
    return;
  }

  const ul = document.createElement("ul");
  ul.className = "place-list";
  data.forEach(u => {
    const li = document.createElement("li");
    li.innerHTML = `
      <div class="admin-user-info">
        <span class="place-name">${u.name}</span>
        <span class="place-id">${u.username}</span>
        <span class="admin-user-meta">${u.phone}${u.created_by ? " · Added by " + u.created_by : ""}</span>
      </div>
      <button class="btn-danger" data-uid="${u.uid}" title="Delete user">✕</button>`;
    li.querySelector(".btn-danger").onclick = () => deleteUser(u.uid, u.username);
    ul.appendChild(li);
  });
  document.getElementById("usersList").innerHTML = "";
  document.getElementById("usersList").appendChild(ul);
}

/* ── Load record count ── */
async function loadRecordCount() {
  const r = await fetch("/api/attendance", { credentials: "same-origin" });
  const data = await r.json().catch(() => []);
  document.getElementById("totalRecords").textContent = Array.isArray(data) ? data.length : "—";
}

/* ── Delete user ── */
async function deleteUser(uid, username) {
  if (!confirm(`Delete user "${username}"? This cannot be undone.`)) return;
  const { ok, data } = await aFetch(`/api/admin/users/${uid}`, { method: "DELETE" });
  if (ok) {
    loadUsers();
  } else {
    alert(data.error || "Could not delete user");
  }
}

/* ── Create user ── */
document.getElementById("createUserBtn").onclick = async () => {
  const name     = document.getElementById("newName").value.trim();
  const phone    = document.getElementById("newPhone").value.trim();
  const username = document.getElementById("newUsername").value.trim().toLowerCase();
  const password = document.getElementById("newPassword").value;

  if (!name || !phone || !username || !password)
    return say("createMsg", "Fill in all fields", false);
  if (password.length < 8)
    return say("createMsg", "Password must be at least 8 characters", false);

  const btn = document.getElementById("createUserBtn");
  btn.disabled = true; btn.textContent = "Creating…";

  const { ok, data } = await aFetch("/api/admin/create-user", {
    method: "POST",
    body: JSON.stringify({ name, phone, username, password }),
  });

  btn.disabled = false; btn.textContent = "Create User";

  if (ok) {
    say("createMsg", `✓ User "${data.username}" created`, true);
    document.getElementById("newName").value = "";
    document.getElementById("newPhone").value = "";
    document.getElementById("newUsername").value = "";
    document.getElementById("newPassword").value = "";
    loadUsers();
  } else {
    say("createMsg", data.error || "Failed to create user", false);
  }
};

/* ── Password toggle ── */
const createPwToggle = document.getElementById("createPwToggle");
if (createPwToggle) {
  createPwToggle.onclick = () => {
    const inp  = document.getElementById("newPassword");
    const icon = document.getElementById("createPwEye");
    const show = inp.type === "password";
    inp.type = show ? "text" : "password";
    icon.innerHTML = show ? "&#128064;" : "&#128065;";
  };
}

/* ── Init: admin-only page ── */
(async () => {
  const { ok, data } = await aFetch("/api/auth/me");
  if (!ok || data.role !== "admin") {
    window.location.replace("/login");
    return;
  }
  window.AUTH = { user: data };
  // updateNav is defined in auth.js
  if (typeof updateNav === "function") updateNav(data);
  loadUsers();
  loadRecordCount();
})();
