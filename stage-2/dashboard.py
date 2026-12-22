"""The operations dashboard: one self-contained page served at GET /dashboard.

No token is needed to load the page. The page asks for the operations token, then reads
`GET /summary` and `GET /exposures` from this same service with it (client-side rendering).
Nothing is loaded from any other host: the markup, style and script are all in `PAGE`, and
a Content-Security-Policy in the page only lets it talk to its own origin.
"""

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'">
<link rel="icon" href="data:,">
<title>Exposure dashboard</title>
<style>
:root {
  --bg: #f4f5f7; --panel: #ffffff; --ink: #1b2430; --muted: #566274; --line: #d3d9e2;
  --accent: #1f4fd8; --accent-ink: #ffffff;
  --bad: #9b1c1c; --bad-bg: #fde8e8;
  --warn: #7a4a00; --warn-bg: #fff1d6;
  --ok: #1d5f3a; --ok-bg: #e2f4e8;
  --s1: 4px; --s2: 8px; --s3: 16px; --s4: 24px; --s5: 32px;
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
main { max-width: 1100px; margin: 0 auto; padding: var(--s4) var(--s3) var(--s5); }
h1 { font-size: 1.5rem; margin: 0 0 var(--s1); }
h2 { font-size: 1.1rem; margin: var(--s4) 0 var(--s2); }
.lede { color: var(--muted); margin: 0 0 var(--s3); }
form.open { display: flex; flex-wrap: wrap; gap: var(--s2); align-items: flex-end;
  background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: var(--s3); }
.field { display: flex; flex-direction: column; gap: var(--s1); flex: 1 1 260px; }
label { font-weight: 600; font-size: .9rem; }
input, select, button { font: inherit; min-height: 44px; border-radius: 6px; }
input, select { border: 1px solid #8793a6; padding: 0 var(--s2); background: #fff; color: var(--ink); }
button { border: 1px solid var(--accent); background: var(--accent); color: var(--accent-ink);
  padding: 0 var(--s3); cursor: pointer; font-weight: 600; }
button.secondary { background: #fff; color: var(--accent); }
button:disabled { opacity: .6; cursor: progress; }
:focus-visible { outline: 3px solid #f2a900; outline-offset: 2px; }
.error { margin-top: var(--s3); padding: var(--s2) var(--s3); border-radius: 6px;
  background: var(--bad-bg); color: var(--bad); border: 1px solid var(--bad); font-weight: 600; }
.status { margin: var(--s2) 0 0; color: var(--muted); min-height: 1.5em; }
.status.stale { color: var(--warn); font-weight: 600; }
.tiles { display: grid; gap: var(--s3); grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  margin: 0; padding: 0; list-style: none; }
.tile { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: var(--s3); }
.tile .name { color: var(--muted); font-size: .85rem; display: block; }
.tile .value { font-size: 1.9rem; font-weight: 700; font-variant-numeric: tabular-nums; }
.tile.risk { border-color: var(--accent); }
.toolbar { display: flex; flex-wrap: wrap; gap: var(--s2); align-items: flex-end; margin: var(--s4) 0 var(--s2); }
.toolbar .field { flex: 0 1 240px; }
.tablewrap { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: var(--s2) var(--s3); border-bottom: 1px solid var(--line); vertical-align: top; }
th { font-size: .8rem; color: var(--muted); background: #eef1f6; }
tbody tr:last-child td { border-bottom: 0; }
td.num { font-variant-numeric: tabular-nums; }
.badge { display: inline-block; padding: 0 var(--s2); border-radius: 999px; font-weight: 700;
  font-size: .85rem; border: 1px solid currentColor; }
.badge.exploited { color: var(--bad); background: var(--bad-bg); }
.badge.overdue { color: var(--warn); background: var(--warn-bg); }
.badge.open { color: var(--ok); background: var(--ok-bg); }
.empty, .more { color: var(--muted); padding: var(--s3); margin: 0; }
@media (max-width: 640px) {
  main { padding: var(--s3) var(--s2) var(--s4); }
  thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  table, tbody, tr, td { display: block; width: 100%; }
  tr { border-bottom: 1px solid var(--line); padding: var(--s2) 0; }
  tbody tr:last-child { border-bottom: 0; }
  td { border: 0; padding: var(--s1) var(--s3); display: flex; justify-content: space-between; gap: var(--s3); }
  td::before { content: attr(data-label); color: var(--muted); font-size: .85rem; }
  form.open button { flex: 1 1 140px; }
}
</style>
</head>
<body>
<main>
  <h1>Exposure dashboard</h1>
  <p class="lede">What the fleet runs, what it is exposed to, and what is due. For the operations team.</p>

  <form class="open" id="open-form" autocomplete="off">
    <div class="field">
      <label for="token">Operations token</label>
      <input id="token" type="password" data-testid="dashboard-token" autocomplete="off" spellcheck="false">
    </div>
    <button type="submit" data-testid="dashboard-open" id="open">Open</button>
    <button type="button" class="secondary" data-testid="dashboard-refresh" id="refresh">Refresh</button>
  </form>
  <div class="error" role="alert" data-testid="dashboard-error" id="error" hidden></div>
  <p class="status" role="status" aria-live="polite" id="status"></p>

  <section id="fleet" aria-labelledby="fleet-title" hidden>
    <h2 id="fleet-title">Fleet summary</h2>
    <ul class="tiles">
      <li class="tile"><span class="name">Day</span><span class="value" data-testid="summary-day" id="s-day"></span></li>
      <li class="tile"><span class="name">Open exposures</span><span class="value" data-testid="summary-open-exposures" id="s-open"></span></li>
      <li class="tile"><span class="name">Overdue</span><span class="value" data-testid="summary-overdue" id="s-overdue"></span></li>
      <li class="tile"><span class="name">Exploited and open</span><span class="value" data-testid="summary-exploited-open" id="s-exploited"></span></li>
      <li class="tile risk"><span class="name">Risk</span><span class="value" data-testid="summary-risk" id="s-risk"></span></li>
    </ul>

    <div class="toolbar">
      <div class="field">
        <label for="eco">Ecosystem</label>
        <select id="eco" data-testid="exposures-ecosystem">
          <option value="">All ecosystems</option>
          <option value="plain">plain</option>
          <option value="wren">wren</option>
          <option value="heron">heron</option>
          <option value="crane">crane</option>
        </select>
      </div>
    </div>
    <h2 id="exp-title">Open exposures</h2>
    <div class="tablewrap">
      <table aria-labelledby="exp-title">
        <thead><tr>
          <th scope="col">Deployment</th><th scope="col">Advisory</th><th scope="col">Package</th>
          <th scope="col">Running</th><th scope="col">Fix by day</th><th scope="col">State</th>
        </tr></thead>
        <tbody data-testid="exposures" id="rows"></tbody>
      </table>
      <p class="empty" id="empty" hidden>No open exposures in this ecosystem.</p>
      <p class="more" id="more" hidden>Showing the first 50 exposures.</p>
    </div>
  </section>
</main>
<script>
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var token = "", loads = 0, readAt = "";

  function busy(on) {
    $("open").disabled = on; $("refresh").disabled = on;
    document.body.setAttribute("aria-busy", on ? "true" : "false");
  }
  function status(text, stale) {
    var el = $("status"); el.textContent = text; el.className = "status" + (stale ? " stale" : "");
  }
  function clearFleet() {
    $("fleet").hidden = true;
    $("rows").textContent = "";
    ["s-day", "s-open", "s-overdue", "s-exploited", "s-risk"].forEach(function (id) { $(id).textContent = ""; });
  }
  function rejected() {
    clearFleet(); status("");
    $("error").textContent = "That token was not accepted. Enter the operations token to see the fleet.";
    $("error").hidden = false;
  }
  function cell(row, label, text, cls) {
    var td = document.createElement("td");
    td.setAttribute("data-label", label);
    if (cls) { td.className = cls; }
    td.textContent = text;
    row.appendChild(td);
    return td;
  }
  function renderRows(list, more) {
    var body = $("rows");
    body.textContent = "";
    list.forEach(function (e) {
      var key = "exposure-" + e.deployment_id + "/" + e.advisory_id;
      var tr = document.createElement("tr");
      tr.setAttribute("data-testid", key);
      cell(tr, "Deployment", e.deployment_id);
      cell(tr, "Advisory", e.advisory_id);
      cell(tr, "Package", e.ecosystem + " " + e.package).setAttribute("data-testid", key + "-package");
      cell(tr, "Running", e.version).setAttribute("data-testid", key + "-version");
      cell(tr, "Fix by day", String(e.fix_by), "num").setAttribute("data-testid", key + "-due");
      var state = e.exploited ? "exploited" : (e.overdue ? "overdue" : "open");
      var td = document.createElement("td");
      td.setAttribute("data-label", "State");
      td.setAttribute("data-testid", key + "-state");
      var badge = document.createElement("span");
      badge.className = "badge " + state;
      badge.textContent = state;
      td.appendChild(badge);
      tr.appendChild(td);
      body.appendChild(tr);
    });
    $("empty").hidden = list.length > 0;
    $("more").hidden = !more;
  }
  function renderSummary(s) {
    $("s-day").textContent = String(s.day);
    $("s-open").textContent = String(s.open_exposures);
    $("s-overdue").textContent = String(s.overdue);
    $("s-exploited").textContent = String(s.exploited_open);
    $("s-risk").textContent = String(s.risk);
  }
  function validToken(t) { return /^[\x21-\x7e]+$/.test(t); }

  function load() {
    var id = ++loads, t = token, eco = $("eco").value;
    if (!validToken(t)) { rejected(); return; }
    var q = "/exposures?limit=50" + (eco ? "&ecosystem=" + encodeURIComponent(eco) : "");
    var headers = { "Authorization": "Bearer " + t };
    busy(true); status("Loading…");
    var calls = [fetch(q, { headers: headers, cache: "no-store" })];
    calls.push(fetch("/summary", { headers: headers, cache: "no-store" }));
    Promise.all(calls).then(function (rs) {
      if (id !== loads) { return null; }
      if (rs.some(function (r) { return r.status === 401 || r.status === 403; })) { rejected(); return null; }
      if (!rs.every(function (r) { return r.ok; })) { throw new Error("The service answered " + rs.map(function (r) { return r.status; }).join("/")); }
      return Promise.all([rs[0].json(), rs[1].json()]);
    }).then(function (data) {
      if (!data || id !== loads) { return; }
      $("error").hidden = true;
      renderSummary(data[1]);
      renderRows(data[0].exposures, data[0].has_more);
      $("fleet").hidden = false;
      readAt = new Date().toLocaleTimeString();
      status("Updated " + readAt + ".");
    }).catch(function (err) {
      if (id !== loads) { return; }
      status("Could not read the fleet (" + err.message + "). " + ($("fleet").hidden ? "" : "The figures shown may be out of date."), true);
    }).then(function () { if (id === loads) { busy(false); } });
  }

  $("open-form").addEventListener("submit", function (ev) {
    ev.preventDefault(); token = $("token").value; $("error").hidden = true; load();
  });
  $("refresh").addEventListener("click", function () {
    token = $("token").value || token; $("error").hidden = true; load();
  });
  $("eco").addEventListener("change", function () {
    $("rows").textContent = ""; $("empty").hidden = true; $("more").hidden = true; load();
  });
}());
</script>
</body>
</html>
"""
