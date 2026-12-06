const $ = s => document.querySelector(s);
const fmtDate = iso => iso.split("-").reverse().join("-");

function buildText(h) {
  const lines = [`${fmtDate(h.date)} (${h.day})`, ""];
  h.entries.forEach(e => lines.push(`${e.name} T ${e.taruna} + B ${e.balaka} = ${e.total}`));
  lines.push("", `Total Taruna: ${h.total_taruna}`, `Total Balaka: ${h.total_balaka}`,
             `Grand Total: ${h.grand_total}`);
  if (h.submitted_by) lines.push(`Submitted by: ${h.submitted_by}`);
  return lines.join("\n");
}

function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function tr(cells, tag = "td") {
  const r = document.createElement("tr");
  cells.forEach(c => r.appendChild(el(tag, c)));
  return r;
}
function savedAt(iso) {
  if (!iso) return "";
  return "Saved " + new Date(iso).toLocaleString("en-IN", {
    day: "2-digit", month: "2-digit", year: "numeric",
    hour: "numeric", minute: "2-digit", hour12: true,
  });
}

function card(h) {
  const details = el("details", undefined, "rec");
  const summary = document.createElement("summary");

  const chevron   = el("span", "›", "rec-chevron");
  const dateSpan  = document.createElement("span");
  dateSpan.className = "rec-date";
  dateSpan.innerHTML = fmtDate(h.date) + `<span class="rec-day">${h.day}</span>`;

  const totalBadge = el("span", `Total: ${h.grand_total}`, "rec-total");
  const savedSpan  = el("span", savedAt(h.saved_at), "rec-saved");

  summary.append(chevron, dateSpan, totalBadge, savedSpan);

  /* Submitted by badge */
  const metaRow = document.createElement("div");
  metaRow.className = "rec-meta";
  if (h.submitted_by) {
    const byBadge = el("span", `Submitted by: ${h.submitted_by}`, "rec-submitted-by");
    metaRow.appendChild(byBadge);
  }

  /* Table */
  const tbl   = document.createElement("table");
  const thead = document.createElement("thead");
  const tbody = document.createElement("tbody");
  const tfoot = document.createElement("tfoot");
  thead.appendChild(tr(["Name", "Type", "Taruna", "Balaka", "Total"], "th"));
  h.entries.forEach(e => tbody.appendChild(tr([e.name, e.type, e.taruna, e.balaka, e.total])));
  tfoot.appendChild(tr(["Total", "", h.total_taruna, h.total_balaka, h.grand_total]));
  tbl.append(thead, tbody, tfoot);

  const wrap = el("div", undefined, "tbl");
  wrap.appendChild(tbl);

  /* Copy button */
  const copyBtn = el("button", "Copy", "btn-ghost");
  copyBtn.type = "button";
  copyBtn.onclick = async () => {
    try {
      await navigator.clipboard.writeText(buildText(h));
      copyBtn.textContent = "✓ Copied";
      setTimeout(() => { copyBtn.textContent = "Copy"; }, 2000);
    } catch {
      copyBtn.textContent = "Copy failed";
      setTimeout(() => { copyBtn.textContent = "Copy"; }, 2000);
    }
  };

  /* Share button */
  const shareBtn = el("button", "Share", "btn-share");
  shareBtn.type = "button";
  shareBtn.onclick = async () => {
    const text  = buildText(h);
    const title = `Swarajya Sankya — ${fmtDate(h.date)} (${h.day})`;
    if (navigator.share) {
      try { await navigator.share({ title, text }); }
      catch (e) {
        if (e.name !== "AbortError") {
          shareBtn.textContent = "Failed";
          setTimeout(() => { shareBtn.textContent = "Share"; }, 2000);
        }
      }
    } else {
      try {
        await navigator.clipboard.writeText(text);
        shareBtn.textContent = "✓ Copied";
        setTimeout(() => { shareBtn.textContent = "Share"; }, 2000);
      } catch {
        shareBtn.textContent = "Copy failed";
        setTimeout(() => { shareBtn.textContent = "Share"; }, 2000);
      }
    }
  };

  const recActions = el("div", undefined, "rec-actions");
  recActions.append(copyBtn, shareBtn);

  const body = el("div", undefined, "rec-body");
  body.append(metaRow, wrap, recActions);
  details.append(summary, body);
  return details;
}

/* ── Current filter params ── */
function csvParams() {
  const p = new URLSearchParams();
  if ($("#from").value) p.set("from", $("#from").value);
  if ($("#to").value)   p.set("to",   $("#to").value);
  return p;
}

/* ── Load records ── */
async function load(useDates) {
  const p = new URLSearchParams();
  if (useDates) {
    if ($("#from").value) p.set("from", $("#from").value);
    if ($("#to").value)   p.set("to",   $("#to").value);
  }
  const list = $("#list");
  list.innerHTML = "";
  const info = $("#info");
  info.textContent = "Loading…";
  try {
    const r     = await fetch("/api/attendance?" + p, { credentials: "same-origin" });
    const items = await r.json();
    if (!r.ok) throw new Error(items.error || "Could not load records");
    info.textContent = items.length
      ? `${items.length} record${items.length !== 1 ? "s" : ""} found`
      : "No records found. Submit attendance on the Sankya page to see it here.";
    items.forEach(h => list.appendChild(card(h)));
  } catch (e) {
    info.textContent = e.message;
  }
}

/* ── CSV download ── */
$("#downloadCsv").onclick = () => {
  const p = csvParams();
  window.location.href = "/api/attendance/csv?" + p.toString();
};

/* ── Wire events ── */
$("#show").onclick  = () => load(true);
$("#clear").onclick = () => { $("#from").value = ""; $("#to").value = ""; load(false); };
load(false);
