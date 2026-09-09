from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.utils.file_utils import OUTPUT_DIR


HISTORY_PATH = OUTPUT_DIR / "run_history.jsonl"


def append_run_history(entry: dict[str, Any]) -> None:
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        **entry,
    }
    with HISTORY_PATH.open("a", encoding="utf-8") as file:
        file.write(json.dumps(payload, ensure_ascii=False) + "\n")


def list_run_history(limit: int = 100) -> list[dict[str, Any]]:
    if not HISTORY_PATH.exists():
        return []
    entries: list[dict[str, Any]] = []
    with HISTORY_PATH.open("r", encoding="utf-8") as file:
        for line in file:
            text = line.strip()
            if not text:
                continue
            try:
                entries.append(json.loads(text))
            except json.JSONDecodeError:
                entries.append(
                    {
                        "created_at": "",
                        "result_type": "unreadable",
                        "summary": text[:200],
                    }
                )
    return list(reversed(entries[-limit:]))


def clear_run_history() -> None:
    if HISTORY_PATH.exists():
        HISTORY_PATH.unlink()
