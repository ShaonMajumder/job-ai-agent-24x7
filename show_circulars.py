import sqlite3
from config import DB_PATH

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row
rows = conn.execute(
    """
    SELECT c.*, GROUP_CONCAT(cs.source_key, ', ') AS feeds
    FROM circulars c
    LEFT JOIN circular_sources cs ON cs.circular_url = c.url
    GROUP BY c.url
    ORDER BY c.first_seen_at ASC
    """
).fetchall()

for i, r in enumerate(rows, 1):
    print(f"[{i}] {r['title']}")
    print(f"    Org:      {r['organization']}")
    print(f"    Feeds:    {r['feeds']}")
    print(f"    Roles:    {r['roles_summary']}")
    print(f"    Deadline: {r['deadline_text']}")
    print(f"    Apply:    {r['apply_info']}")
    print(f"    Summary:  {r['one_line_summary']}")
    print(f"    Status:   {r['digest_status']}")
    print(f"    URL:      {r['url']}\n")
