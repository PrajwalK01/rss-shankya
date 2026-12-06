const $ = s => document.querySelector(s);

async function api(url, opt = {}) {
  const r = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opt });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "Something went wrong");
  return d;
}

function say(t, ok) {
  const m = $("#msg");
  m.textContent = t;
  m.className = ok ? "ok" : "err";
}

async function load() {
  try {
    const places = await api("/api/places");
    ["Vasathi", "Shakha"].forEach(kind => {
      const ul = $("#" + kind); ul.innerHTML = "";
      const items = places.filter(p => p.type === kind);
      $("#c" + kind).textContent = items.length;

      if (!items.length) {
        ul.innerHTML = `<li class="empty-state">No ${kind} added yet</li>`;
        return;
      }
      items.forEach(p => {
        const li = document.createElement("li");
        li.innerHTML = `
          <div class="place-left">
            <span class="place-name">${p.name}</span>
            <span class="place-id">${p.id}</span>
          </div>
          <button class="btn-danger" aria-label="Delete ${p.name}" title="Delete">✕</button>`;
        li.querySelector(".btn-danger").onclick = async () => {
          if (!confirm(`Delete "${p.name}"?`)) return;
          try {
            await api("/api/places/" + p.id, { method: "DELETE" });
            load();
          } catch (e) { say(e.message, false); }
        };
        ul.appendChild(li);
      });
    });
  } catch (e) {
    say(e.message, false);
  }
}

$("#add").onclick = async () => {
  const name = $("#name").value.trim();
  const type = $("#type").value;
  if (!name || !type) return say("Enter a name and select Shakha or Vasathi", false);
  try {
    const p = await api("/api/places", { method: "POST", body: JSON.stringify({ name, type }) });
    say(`✓ ${p.name} added as ${p.type} (${p.id})`, true);
    $("#name").value = "";
    $("#type").value = "";
    $("#name").focus();
    load();
  } catch (e) { say(e.message, false); }
};

$("#name").addEventListener("keydown", e => { if (e.key === "Enter") $("#add").click(); });
load();
