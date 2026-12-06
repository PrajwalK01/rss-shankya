const $ = s => document.querySelector(s);
const DAYS = ["Sunday","Monday","Tuesday","Wednesday","Thursday","Friday","Saturday"];
let places = [];
const newRow = () => ({ type: "", place: "", t: "", b: "" });
let rows = [newRow()];

const num   = v => Math.max(0, parseInt(v, 10) || 0);
const dayOf = iso => DAYS[new Date(iso + "T00:00:00").getDay()];
const todayISO = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const esc   = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtDate = iso => iso.split("-").reverse().join("-");

/* ── API ─────────────────────────────────────────── */
async function api(url, opt = {}) {
  const r = await fetch(url, {
    credentials: "same-origin",   // send httpOnly auth cookie
    headers: { "Content-Type": "application/json" },
    ...opt,
  });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "Something went wrong");
  return d;
}

/* ── Status message ──────────────────────────────── */
let _msgTimer;
function say(text, ok) {
  const m = $("#msg");
  clearTimeout(_msgTimer);
  m.textContent = text;
  m.className = ok ? "ok" : "err";
  // auto-clear success after 6 s
  if (ok) _msgTimer = setTimeout(() => { m.textContent = ""; m.className = ""; }, 6000);
}

/* ── Toast (big centered overlay after save) ─────── */
function showToast(html) {
  let t = document.getElementById("toast");
  if (!t) {
    t = document.createElement("div");
    t.id = "toast";
    document.body.appendChild(t);
  }
  t.innerHTML = html;
  t.className = "toast toast-in";
  clearTimeout(t._timer);
  t._timer = setTimeout(() => { t.className = "toast toast-out"; }, 3200);
}

/* ── Button loading state ────────────────────────── */
function setLoading(btn, loading) {
  if (loading) {
    btn.dataset.orig = btn.textContent;
    btn.textContent  = "Saving…";
    btn.disabled     = true;
    btn.style.opacity = ".65";
  } else {
    btn.textContent  = btn.dataset.orig || btn.textContent;
    btn.disabled     = false;
    btn.style.opacity = "";
  }
}

/* ── Build copy text ─────────────────────────────── */
function buildText(date, entries) {
  const lines = [`${fmtDate(date)} (${dayOf(date)})`, ""];
  entries.forEach(e => lines.push(`${e.name}  T ${e.taruna}  B ${e.balaka}  = ${e.total}`));
  const tt = entries.reduce((s, e) => s + e.taruna, 0);
  const tb = entries.reduce((s, e) => s + e.balaka, 0);
  lines.push("", `Total Taruna : ${tt}`, `Total Balaka : ${tb}`, `Grand Total  : ${tt + tb}`);
  return lines.join("\n");
}

function currentEntries() {
  return rows.filter(r => r.place).map(r => {
    const p = places.find(x => x.id === r.place);
    const t = num(r.t), b = num(r.b);
    return { place_id: r.place, name: p ? p.name : "?", taruna: t, balaka: b, total: t + b };
  });
}

function refreshTotals() {
  const es = currentEntries();
  const tt = es.reduce((s, e) => s + e.taruna, 0);
  const tb = es.reduce((s, e) => s + e.balaka, 0);
  $("#tt").textContent = tt;
  $("#tb").textContent = tb;
  $("#gt").textContent = tt + tb;
  $("#preview").value  = es.length ? buildText($("#date").value, es) : "";
  document.querySelectorAll(".row").forEach((el, i) => {
    const box = el.querySelector(".tot-box");
    if (box) box.textContent = num(rows[i].t) + num(rows[i].b);
  });
}

/* ── Render rows ─────────────────────────────────── */
function render() {
  const box = $("#rows");
  box.innerHTML = "";
  rows.forEach((r, i) => {
    const taken = rows.filter((_, j) => j !== i).map(x => x.place);
    const el    = document.createElement("div");
    el.className = "row";
    const list  = places.filter(p => p.type === r.type);
    el.innerHTML = `
      <div class="types">
        <button type="button" data-type="Shakha"  class="${r.type==="Shakha"  ? "on" : ""}">Shakha</button>
        <button type="button" data-type="Vasathi" class="${r.type==="Vasathi" ? "on" : ""}">Vasathi</button>
      </div>
      <select aria-label="Select name" ${r.type ? "" : "disabled"} style="margin-bottom:10px">
        <option value="">${r.type ? "Select " + r.type : "Choose Shakha or Vasathi first"}</option>
        ${list.map(p => `<option value="${p.id}"
          ${taken.includes(p.id) ? "disabled" : ""}
          ${p.id === r.place    ? "selected" : ""}
          >${esc(p.name)}</option>`).join("")}
      </select>
      <div class="row-nums">
        <div><label>Taruna</label>
          <input class="num" data-k="t" inputmode="numeric" value="${r.t}" placeholder="0">
        </div>
        <div><label>Balaka</label>
          <input class="num" data-k="b" inputmode="numeric" value="${r.b}" placeholder="0">
        </div>
        <div><label>Total</label>
          <div class="tot-box">${num(r.t)+num(r.b)}</div>
        </div>
        <button class="btn-danger" type="button" aria-label="Remove row" title="Remove">✕</button>
      </div>`;

    el.querySelectorAll(".types button").forEach(b => b.onclick = () => {
      if (r.type !== b.dataset.type) { r.type = b.dataset.type; r.place = ""; render(); }
    });
    el.querySelector("select").onchange = e => { r.place = e.target.value; render(); };
    el.querySelectorAll(".num").forEach(inp => inp.oninput = () => {
      inp.value = inp.value.replace(/\D/g, "");
      r[inp.dataset.k] = inp.value;
      refreshTotals();
    });
    el.querySelector(".btn-danger").onclick = () => {
      rows.splice(i, 1);
      if (!rows.length) rows.push(newRow());
      render();
    };
    box.appendChild(el);
  });
  refreshTotals();
}

/* ── Load places — public, no auth needed ────────── */
async function loadPlaces() {
  try {
    const r = await fetch("/api/places", { credentials: "same-origin" });
    if (!r.ok) throw new Error("Could not load");
    places = await r.json();
  } catch(e) {
    say("Could not load Shakha/Vasathi list: " + e.message, false);
    places = [];
  }
  render();
}

/* ── Copy ────────────────────────────────────────── */
async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    say("Copied to clipboard", true);
  } catch {
    try { $("#preview").select(); document.execCommand("copy"); say("Copied", true); }
    catch { say("Copy failed — please copy manually", false); }
  }
}

/* ── Share (native sheet on mobile, copy fallback) ── */
async function share(text, title) {
  if (navigator.share) {
    try {
      await navigator.share({ title: title || "Swarajya Sankya", text });
      say("Shared", true);
    } catch (e) {
      // user cancelled — no error needed
      if (e.name !== "AbortError") say("Share failed", false);
    }
  } else {
    // Desktop: no native share — copy instead
    await copy(text);
    say("Copied to clipboard (share not supported on this device)", true);
  }
}

/* ── Reset form after successful save ───────────── */
function resetForm() {
  rows = [newRow()];
  render();
  $("#preview").value = "";
  // keep the date so user can submit another entry for same day
}

/* ── Wire up events ──────────────────────────────── */
$("#addRow").onclick  = () => { rows.push(newRow()); render(); };
$("#date").onchange   = () => { $("#day").textContent = dayOf($("#date").value); refreshTotals(); };
$("#copy").onclick    = () => {
  const t = $("#preview").value;
  t ? copy(t) : say("Fill in at least one entry first", false);
};
$("#share").onclick   = () => {
  const t = $("#preview").value;
  if (!t) return say("Fill in at least one entry first", false);
  const dateLabel = `${fmtDate($("#date").value)} (${dayOf($("#date").value)})`;
  share(t, `Swarajya Sankya — ${dateLabel}`);
};

$("#submit").onclick = async () => {
  // Block submit if not logged in
  if (!window.AUTH || !window.AUTH.user) {
    say("Please login to submit attendance", false);
    // Scroll msg into view on mobile
    $("#msg").scrollIntoView({ behavior: "smooth", block: "center" });
    return;
  }

  const es  = currentEntries();
  if (!es.length) return say("Select at least one Shakha / Vasathi", false);

  const btn = $("#submit");
  setLoading(btn, true);

  try {
    await api("/api/attendance", {
      method: "POST",
      body: JSON.stringify({
        date:    $("#date").value,
        entries: es.map(e => ({ place_id: e.place_id, taruna: e.taruna, balaka: e.balaka }))
      })
    });

    const dateLabel  = `${fmtDate($("#date").value)} (${dayOf($("#date").value)})`;
    const grandTotal = es.reduce((s, e) => s + e.total, 0);
    const submitter  = window.AUTH && window.AUTH.user ? window.AUTH.user.username : "";

    say(`Saved — ${dateLabel}`, true);

    showToast(`
      <div class="toast-icon">✓</div>
      <div class="toast-title">Attendance Saved</div>
      <div class="toast-detail">${dateLabel}</div>
      ${submitter ? `<div class="toast-detail" style="font-size:.7rem;opacity:.7">by ${submitter}</div>` : ""}
      <div class="toast-total">Grand Total <strong>${grandTotal}</strong></div>
    `);

    // 3. Reset form so it's clear the save worked
    resetForm();

  } catch (e) {
    say(e.message, false);
  } finally {
    setLoading(btn, false);
  }
};

/* ── Init ────────────────────────────────────────── */
$("#date").value          = todayISO();
$("#day").textContent     = dayOf($("#date").value);
loadPlaces();
