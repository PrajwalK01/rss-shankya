/* ── Keep-alive ping every 3 minutes ──────────────────
   Prevents Render free tier from spinning down.
   Fires a lightweight GET /ping — no Firebase read.
─────────────────────────────────────────────────────── */
(function () {
  const INTERVAL = 3 * 60 * 1000; // 3 minutes
  function ping() {
    fetch("/ping", { method: "GET", cache: "no-store" })
      .catch(() => {}); // silent — user doesn't need to know
  }
  // First ping after 1 min (page just loaded, server already warm)
  setTimeout(ping, 60 * 1000);
  // Then every 3 min
  setInterval(ping, INTERVAL);
})();
