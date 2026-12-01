import json
import sqlite3
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from config import DB_PATH, DIGEST_DIR, DIGEST_TIMES, LLM_MODEL, LOG_PATH, POLL_INTERVAL_MINUTES

HOST = "127.0.0.1"
PORT = 8050

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Gov Job Circular AI Agent</title>
  <style>
    :root {
      --bg: #0b1120;
      --panel: #131c31;
      --panel-2: #0f172a;
      --text: #f8fafc;
      --muted: #94a3b8;
      --border: #26344f;
      --accent: #38bdf8;
      --accent-2: #22c55e;
      --warn: #f59e0b;
      --stale: #64748b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }
    header {
      background: linear-gradient(135deg, #131c31 0%, #0f172a 100%);
      border-bottom: 1px solid var(--border);
      padding: 16px 24px;
      position: sticky;
      top: 0;
      z-index: 10;
    }
    .header-inner {
      max-width: 1280px;
      margin: 0 auto;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 14px;
    }
    .eyebrow {
      font-size: 0.72rem;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--accent);
      margin-bottom: 4px;
    }
    header h1 {
      margin: 0;
      font-size: 1.25rem;
      font-weight: 800;
    }
    .brand-sub {
      margin: 4px 0 0;
      font-size: 0.85rem;
      color: var(--muted);
    }
    .meta-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
      font-size: 0.82rem;
      color: var(--muted);
    }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 11px;
      border-radius: 999px;
      font-weight: 700;
      border: 1px solid transparent;
    }
    .pill.live {
      background: rgba(34, 197, 94, 0.16);
      color: #4ade80;
      border-color: rgba(34, 197, 94, 0.42);
    }
    .pill.idle {
      background: rgba(245, 158, 11, 0.15);
      color: #fbbf24;
      border-color: rgba(245, 158, 11, 0.4);
    }
    .pill.offline {
      background: rgba(100, 116, 139, 0.18);
      color: #cbd5e1;
      border-color: rgba(100, 116, 139, 0.4);
    }
    .pill.local {
      background: rgba(56, 189, 248, 0.14);
      color: #7dd3fc;
      border-color: rgba(56, 189, 248, 0.35);
      font-weight: 600;
    }
    .dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--accent-2);
    }
    .pill.live .dot {
      box-shadow: 0 0 8px rgba(74, 222, 128, 0.9);
    }
    .pill.idle .dot {
      background: var(--warn);
    }
    .pill.offline .dot {
      background: var(--stale);
    }
    button, select, input {
      background: var(--panel-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 7px 12px;
      font-size: 0.88rem;
    }
    button {
      cursor: pointer;
      font-weight: 600;
    }
    button:hover {
      border-color: var(--accent);
    }
    main {
      max-width: 1280px;
      margin: 0 auto;
      padding: 20px 24px 48px;
    }
    .top-grid {
      display: grid;
      grid-template-columns: minmax(0, 1.45fr) minmax(300px, 1fr);
      gap: 14px;
      margin-bottom: 18px;
      align-items: stretch;
    }
    @media (max-width: 960px) {
      .top-grid {
        grid-template-columns: 1fr;
      }
    }
    .left-stack {
      display: flex;
      flex-direction: column;
      gap: 14px;
      min-width: 0;
    }
    .hero-strip {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
      gap: 10px;
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 16px;
      font-size: 0.82rem;
      color: var(--muted);
    }
    .hero-strip strong {
      color: var(--text);
      display: block;
      font-size: 0.85rem;
      margin-bottom: 2px;
    }
    .stats {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
    }
    @media (max-width: 640px) {
      .stats {
        grid-template-columns: repeat(2, minmax(0, 1fr));
      }
    }
    .stat-card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 13px 15px;
      min-width: 0;
    }
    .stat-label {
      font-size: 0.74rem;
      color: var(--muted);
      text-transform: uppercase;
      letter-spacing: 0.04em;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .stat-value {
      font-size: 1.5rem;
      font-weight: 700;
      margin-top: 4px;
    }
    .live-log-panel {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      height: 100%;
      max-height: 100%;
      min-height: 0;
      min-width: 0;
      overflow: hidden;
    }
    .live-log-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 8px;
    }
    .live-log-header h2 {
      margin: 0;
      font-size: 0.92rem;
      display: inline-flex;
      align-items: center;
      gap: 8px;
    }
    .live-tag {
      font-size: 0.68rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      padding: 2px 7px;
      border-radius: 999px;
      background: rgba(56, 189, 248, 0.16);
      color: #7dd3fc;
      border: 1px solid rgba(56, 189, 248, 0.35);
    }
    .live-log-meta {
      font-size: 0.74rem;
      color: var(--muted);
    }
    .live-log-panel pre {
      flex: 1 1 0;
      height: 0;
      min-height: 0;
      max-height: none;
      overflow: auto;
      font-size: 0.74rem;
      line-height: 1.4;
      padding: 10px 12px;
    }
    .controls {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 18px;
    }
    .controls input {
      flex: 1 1 260px;
    }
    .cards {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
      gap: 14px;
    }
    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 12px;
    }
    .card-top {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 8px;
    }
    .title {
      margin: 0;
      font-size: 1rem;
      font-weight: 700;
    }
    .badge {
      font-size: 0.74rem;
      font-weight: 700;
      padding: 3px 8px;
      border-radius: 999px;
      white-space: nowrap;
      text-transform: uppercase;
    }
    .badge.pending {
      background: rgba(245, 158, 11, 0.18);
      color: #fbbf24;
      border: 1px solid rgba(245, 158, 11, 0.4);
    }
    .badge.sent {
      background: rgba(34, 197, 94, 0.18);
      color: #4ade80;
      border: 1px solid rgba(34, 197, 94, 0.4);
    }
    .kv {
      font-size: 0.86rem;
      margin: 4px 0;
      color: var(--text);
    }
    .kv span.k {
      color: var(--muted);
      font-weight: 600;
    }
    .summary {
      font-size: 0.86rem;
      color: #cbd5e1;
      background: var(--panel-2);
      border-radius: 8px;
      padding: 10px;
      margin-top: 6px;
    }
    .card-footer {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      border-top: 1px solid var(--border);
      padding-top: 10px;
      font-size: 0.78rem;
      color: var(--muted);
    }
    .card-footer a {
      color: var(--accent);
      text-decoration: none;
      font-weight: 600;
    }
    .card-footer a:hover {
      text-decoration: underline;
    }
    pre {
      margin: 0;
      max-height: 240px;
      overflow: auto;
      background: var(--panel-2);
      padding: 12px;
      border-radius: 8px;
      font-size: 0.78rem;
      color: #cbd5e1;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .empty {
      grid-column: 1 / -1;
      text-align: center;
      padding: 36px;
      background: var(--panel);
      border: 1px dashed var(--border);
      border-radius: 12px;
      color: var(--muted);
    }
  </style>
</head>
<body>
  <header>
    <div class="header-inner">
      <div>
        <div class="eyebrow">24/7 Autonomous Agent &bull; 100% Locally Hosted</div>
        <h1>Gov Job Circular AI Agent</h1>
        <p class="brand-sub">Continuous background monitoring, local LLM classification &amp; structured extraction on your machine</p>
      </div>
      <div class="meta-bar">
        <span id="agentLiveBadge" class="pill offline"><span class="dot"></span><span id="agentLiveText">Checking Agent...</span></span>
        <span class="pill local">Hosted Locally (127.0.0.1)</span>
        <span id="lastUpdated">Updating...</span>
        <button id="refreshBtn" type="button">Refresh Now</button>
      </div>
    </div>
  </header>

  <main>
    <section class="top-grid">
      <div class="left-stack">
        <div class="hero-strip">
          <div>
            <strong>Always-On 24/7 Loop</strong>
            Polls every <span id="metaPoll">-</span> min &bull; Digests at <span id="metaDigests">-</span>
          </div>
          <div>
            <strong>Self-Hosted Local AI</strong>
            Model: <span id="metaModel">-</span> via llamafile
          </div>
          <div>
            <strong>Local Private Storage</strong>
            SQLite DB &amp; Markdown digests stored locally on disk
          </div>
        </div>

        <div class="stats">
          <div class="stat-card">
            <div class="stat-label">Total Circulars</div>
            <div class="stat-value" id="statTotal">0</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Pending Digest</div>
            <div class="stat-value" id="statPending">0</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Included in Digest</div>
            <div class="stat-value" id="statSent">0</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Digest Files</div>
            <div class="stat-value" id="statDigests">0</div>
          </div>
        </div>
      </div>

      <aside class="live-log-panel">
        <div class="live-log-header">
          <h2>Live Agent Log <span class="live-tag">Stream</span></h2>
          <span class="live-log-meta" id="logLineCount">Auto-scroll</span>
        </div>
        <pre id="logTail">Loading live agent logs...</pre>
      </aside>
    </section>

    <section class="controls">
      <input id="searchInput" type="search" placeholder="Search title, organization, roles, deadline..." />
      <select id="statusFilter">
        <option value="all">All Statuses</option>
        <option value="pending">Pending Only</option>
        <option value="sent">Sent Only</option>
      </select>
      <select id="feedFilter">
        <option value="all">All Feeds</option>
      </select>
    </section>

    <section class="cards" id="cardsContainer">
      <div class="empty">Loading circulars...</div>
    </section>
  </main>

  <script>
    let allItems = [];

    function esc(s) {
      return String(s ?? "").replace(/[&<>"']/g, function (c) {
        return {
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;"
        }[c];
      });
    }

    function applyAgentBadge(agent) {
      const badge = document.getElementById("agentLiveBadge");
      const label = document.getElementById("agentLiveText");
      const state = agent && agent.state ? agent.state : "offline";
      badge.className = "pill " + state;
      label.textContent = (agent && agent.label) ? agent.label : "Agent Status Unknown";
      badge.title = (agent && agent.detail) ? agent.detail : "";
    }

    function populateFeeds(items) {
      const select = document.getElementById("feedFilter");
      const current = select.value;
      const feeds = new Set();
      items.forEach(function (it) {
        (it.feeds || "").split(",").map(function (x) { return x.trim(); }).filter(Boolean).forEach(function (f) {
          feeds.add(f);
        });
      });
      select.innerHTML = '<option value="all">All Feeds</option>' +
        Array.from(feeds).sort().map(function (f) {
          return '<option value="' + esc(f) + '">' + esc(f) + '</option>';
        }).join("");
      if ([...select.options].some(function (o) { return o.value === current; })) {
        select.value = current;
      }
    }

    function renderCards() {
      const q = document.getElementById("searchInput").value.trim().toLowerCase();
      const status = document.getElementById("statusFilter").value;
      const feed = document.getElementById("feedFilter").value;
      const container = document.getElementById("cardsContainer");

      const filtered = allItems.filter(function (it) {
        if (status !== "all" && it.digest_status !== status) return false;
        if (feed !== "all") {
          const itemFeeds = (it.feeds || "").split(",").map(function (x) { return x.trim(); });
          if (!itemFeeds.includes(feed)) return false;
        }
        if (q) {
          const hay = [
            it.title, it.organization, it.roles_summary,
            it.deadline_text, it.apply_info, it.one_line_summary, it.feeds
          ].join(" ").toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      if (!filtered.length) {
        container.innerHTML = '<div class="empty">No matching circulars found.</div>';
        return;
      }

      container.innerHTML = filtered.map(function (it) {
        const badgeClass = it.digest_status === "sent" ? "badge sent" : "badge pending";
        return (
          '<article class="card">' +
            '<div>' +
              '<div class="card-top">' +
                '<h3 class="title">' + esc(it.title) + '</h3>' +
                '<span class="' + badgeClass + '">' + esc(it.digest_status || "pending") + '</span>' +
              '</div>' +
              '<div class="kv"><span class="k">Organization:</span> ' + esc(it.organization || "Unknown") + '</div>' +
              '<div class="kv"><span class="k">Roles:</span> ' + esc(it.roles_summary || "N/A") + '</div>' +
              '<div class="kv"><span class="k">Deadline:</span> ' + esc(it.deadline_text || "Not specified") + '</div>' +
              '<div class="kv"><span class="k">Apply:</span> ' + esc(it.apply_info || "Verify on source") + '</div>' +
              '<div class="summary">' + esc(it.one_line_summary || "") + '</div>' +
            '</div>' +
            '<div class="card-footer">' +
              '<span>Feeds: ' + esc(it.feeds || "-") + ' | Seen: ' + esc(it.first_seen_at || "") + '</span>' +
              '<a href="' + esc(it.url) + '" target="_blank" rel="noopener noreferrer">Open Link &rarr;</a>' +
            '</div>' +
          '</article>'
        );
      }).join("");
    }

    async function loadData() {
      try {
        const res = await fetch("/api/circulars", { cache: "no-store" });
        const data = await res.json();
        allItems = data.circulars || [];

        applyAgentBadge(data.agent);
        document.getElementById("statTotal").textContent = (data.stats && data.stats.total != null) ? data.stats.total : 0;
        document.getElementById("statPending").textContent = (data.stats && data.stats.pending != null) ? data.stats.pending : 0;
        document.getElementById("statSent").textContent = (data.stats && data.stats.sent != null) ? data.stats.sent : 0;
        document.getElementById("statDigests").textContent = (data.stats && data.stats.digests != null) ? data.stats.digests : 0;
        document.getElementById("metaPoll").textContent = (data.stats && data.stats.poll_interval_minutes != null) ? data.stats.poll_interval_minutes : "-";
        document.getElementById("metaDigests").textContent = (data.stats && data.stats.digest_times && data.stats.digest_times.length) ? data.stats.digest_times.join(", ") : "-";
        document.getElementById("metaModel").textContent = (data.stats && data.stats.llm_model) ? data.stats.llm_model : "Local LLM";

        const logPre = document.getElementById("logTail");
        const logText = data.log_tail || "(No log entries yet)";
        const wasNearBottom = logPre.scrollTop + logPre.clientHeight >= logPre.scrollHeight - 24;
        logPre.textContent = logText;
        if (wasNearBottom) {
          logPre.scrollTop = logPre.scrollHeight;
        }
        const lineCount = data.log_tail ? data.log_tail.split(String.fromCharCode(13)).join("").split(String.fromCharCode(10)).length : 0;
        document.getElementById("logLineCount").textContent = lineCount + " recent lines";

        document.getElementById("lastUpdated").textContent = "Updated: " + new Date().toLocaleTimeString();

        populateFeeds(allItems);
        renderCards();
      } catch (err) {
        document.getElementById("lastUpdated").textContent = "Refresh error";
      }
    }

    document.getElementById("refreshBtn").addEventListener("click", loadData);
    document.getElementById("searchInput").addEventListener("input", renderCards);
    document.getElementById("statusFilter").addEventListener("change", renderCards);
    document.getElementById("feedFilter").addEventListener("change", renderCards);

    loadData();
    setInterval(loadData, 15000);
  </script>
</body>
</html>
"""


def _read_log_lines(max_lines: int = 30) -> list[str]:
    if not LOG_PATH.exists():
        return []
    return LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()[-max_lines:]


def _get_agent_status() -> dict:
    if not LOG_PATH.exists():
        return {
            "state": "offline",
            "label": "Agent Offline",
            "detail": "No agent.log found yet.",
        }

    age_seconds = max(0.0, datetime.now().timestamp() - LOG_PATH.stat().st_mtime)
    recent_lines = _read_log_lines(20)
    last_line = recent_lines[-1] if recent_lines else ""

    stale_threshold = max(120.0, POLL_INTERVAL_MINUTES * 60.0 * 2.5)
    if age_seconds <= 90:
        return {
            "state": "live",
            "label": "24/7 Agent Live",
            "detail": f"Log updated {int(age_seconds)}s ago ({last_line})",
        }
    if age_seconds <= stale_threshold:
        return {
            "state": "idle",
            "label": "Agent Sleeping / Standby",
            "detail": f"Last log activity {int(age_seconds)}s ago (next poll every {POLL_INTERVAL_MINUTES}m).",
        }
    return {
        "state": "offline",
        "label": "Agent Idle / Stopped",
        "detail": f"No log updates for {int(age_seconds)}s.",
    }


def _count_digests() -> int:
    if not DIGEST_DIR.exists():
        return 0
    return sum(1 for _ in DIGEST_DIR.glob("*.md"))


def query_payload() -> dict:
    circulars = []
    total = 0
    pending = 0
    sent = 0

    if DB_PATH.exists():
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        try:
            total = conn.execute("SELECT COUNT(*) FROM circulars").fetchone()[0]
            pending = conn.execute("SELECT COUNT(*) FROM circulars WHERE digest_status = 'pending'").fetchone()[0]
            sent = conn.execute("SELECT COUNT(*) FROM circulars WHERE digest_status = 'sent'").fetchone()[0]
            rows = conn.execute(
                """
                SELECT
                    c.url,
                    c.title,
                    c.organization,
                    c.roles_summary,
                    c.deadline_text,
                    c.apply_info,
                    c.one_line_summary,
                    c.digest_status,
                    c.first_seen_at,
                    COALESCE(GROUP_CONCAT(cs.source_key, ', '), '') AS feeds
                FROM circulars c
                LEFT JOIN circular_sources cs ON cs.circular_url = c.url
                GROUP BY c.url
                ORDER BY c.first_seen_at DESC, c.rowid DESC
                """
            ).fetchall()
            circulars = [dict(r) for r in rows]
        finally:
            conn.close()

    return {
        "agent": _get_agent_status(),
        "stats": {
            "total": total,
            "pending": pending,
            "sent": sent,
            "digests": _count_digests(),
            "poll_interval_minutes": POLL_INTERVAL_MINUTES,
            "digest_times": DIGEST_TIMES,
            "llm_model": LLM_MODEL,
        },
        "circulars": circulars,
        "log_tail": "\n".join(_read_log_lines(30)),
    }


class DashboardHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/circulars":
            body = json.dumps(query_payload(), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path in ("/", "/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args) -> None:
        return


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), DashboardHandler)
    print(f"24/7 Local AI Dashboard running at http://{HOST}:{PORT} (reading {DB_PATH})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
