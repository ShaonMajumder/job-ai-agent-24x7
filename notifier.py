from datetime import datetime
from pathlib import Path
from config import DIGEST_DIR
from db import get_pending_circulars, mark_circulars_sent


def write_scheduled_digest(db_path: Path, digest_dir: Path = DIGEST_DIR) -> Path | None:
    pending = get_pending_circulars(db_path)
    if not pending:
        return None

    digest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
    out_file = digest_dir / f"digest_{stamp}.md"

    lines = [
        f"# Government Job Circular Digest ({datetime.now().strftime('%Y-%m-%d %H:%M')})",
        "",
        f"Total new circulars: **{len(pending)}**",
        "",
    ]
    for idx, item in enumerate(pending, start=1):
        lines.extend(
            [
                f"## {idx}. {item['title']}",
                f"- **Organization:** {item.get('organization') or 'N/A'}",
                f"- **Matched Feeds:** {item.get('matched_feeds') or 'N/A'}",
                f"- **Roles:** {item.get('roles_summary') or 'N/A'}",
                f"- **Deadline:** {item.get('deadline_text') or 'N/A'}",
                f"- **Apply Info:** {item.get('apply_info') or 'N/A'}",
                f"- **Summary:** {item.get('one_line_summary') or ''}",
                f"- **Link:** {item['url']}",
                "",
            ]
        )

    out_file.write_text("\n".join(lines), encoding="utf-8")
    mark_circulars_sent(db_path, [p["url"] for p in pending], str(out_file))
    return out_file
