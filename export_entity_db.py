"""Export the corporate DB (knowledge/wiki entities) as one self-contained HTML.

Usage:
    python export_entity_db.py [--out outputs/entity_db_snapshot.html]

The output embeds every entity page and relation into the same viewer served at
/db, so the file opens by double-click — no server, no API key. Read-only:
management actions (alias registration) are hidden in snapshot mode.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from app.core.wiki_entities import EntityStore

TEMPLATE = Path(__file__).resolve().parent / "app" / "web" / "entity_db.html"
DEFAULT_OUT = Path(__file__).resolve().parent / "outputs" / "entity_db_snapshot.html"


def build_snapshot(store: EntityStore) -> dict:
    entities = store.list_entities()
    details: dict[str, dict] = {}
    for kind_plural, kind in (("events", "event"), ("companies", "company")):
        for summary in entities[kind_plural]:
            entity = store.get_entity(kind, summary["id"])
            if entity is not None:
                details[f"{kind}/{summary['id']}"] = entity
    return {
        "entities": entities,
        "details": details,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    snapshot = build_snapshot(EntityStore())
    payload = json.dumps(snapshot, ensure_ascii=False).replace("</", "<\\/")
    injection = f"<script>window.EMBEDDED = {payload};</script>\n<script>"

    html = TEMPLATE.read_text(encoding="utf-8")
    marker = "<script>"
    if marker not in html:
        raise SystemExit("entity_db.html: script marker not found")
    html = html.replace(marker, injection, 1)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(html, encoding="utf-8")
    counts = snapshot["entities"]
    print(
        f"Exported {args.out} | events {len(counts['events'])}, "
        f"companies {len(counts['companies'])}, {args.out.stat().st_size // 1024}KB"
    )


if __name__ == "__main__":
    main()
