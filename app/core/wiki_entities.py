"""Entity identity and knowledge layer backed by Markdown wiki pages.

Division of labor with the JSON cache (see docs/proposal-wiki-managed-cache-identity.md):

- ``cache/`` keeps doing computation reuse: exact keys, typed payloads, TTL,
  hash-chain invalidation. Nothing here replaces it.
- This module owns *entity identity* (which strings mean the same event or
  company) and *slow-changing entity knowledge* (accumulated company research).

Identity is the fix for the observed cache-split bug: similarity verdicts used
to be re-asked per call site with a nondeterministic LLM judge, so one run
could key its upstream and downstream caches under different canonical events.
Here every verdict is recorded permanently as an alias on the entity page, so
the first resolution decides and every later resolution — same run or next
week — is an exact, zero-call lookup.

Pages are Markdown with a minimal frontmatter block. Values are JSON-encoded
per line so round-tripping needs no YAML dependency:

    ---
    id: "hbm-super-supply"
    canonical: "HBM super supply"
    aliases: ["HBM super supply", "HBM supply shortage worsens ..."]
    first_seen: "2026-08-04"
    ---
    (free-form Markdown body)

Writes are deterministic (code, not LLM), so accumulated pages cannot drift.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app.utils.file_utils import PROJECT_ROOT

KNOWLEDGE_ROOT = PROJECT_ROOT / "knowledge"

_FRONTMATTER_MARKER = "---"


def _now_date() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def normalize_alias(text: str) -> str:
    """Whitespace/case-insensitive form used for alias equality."""
    return " ".join(str(text).casefold().split())


def _slugify(text: str, max_length: int = 48) -> str:
    """ASCII slug for filenames; falls back to a hash for non-Latin text."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.casefold()).strip("-")
    slug = slug[:max_length].rstrip("-")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
    if not slug:
        return digest
    return f"{slug}-{digest}" if len(slug) < 6 else slug


@dataclass
class EntityPage:
    path: Path
    meta: dict[str, Any]
    body: str

    @property
    def entity_id(self) -> str:
        return str(self.meta.get("id", self.path.stem))


@dataclass
class EventResolution:
    event_id: str
    canonical: str
    is_new: bool = False
    via: str = "exact"  # exact | similarity | new
    matched_from: str = ""


@dataclass
class CompanyResolution:
    company_id: str
    canonical: str
    is_new: bool = False


def _parse_page(path: Path) -> EntityPage:
    text = path.read_text(encoding="utf-8")
    meta: dict[str, Any] = {}
    body = text
    if text.startswith(_FRONTMATTER_MARKER):
        lines = text.splitlines()
        try:
            end = lines.index(_FRONTMATTER_MARKER, 1)
        except ValueError:
            end = -1
        if end > 0:
            for line in lines[1:end]:
                if ":" not in line:
                    continue
                key, _, raw_value = line.partition(":")
                try:
                    meta[key.strip()] = json.loads(raw_value.strip())
                except (json.JSONDecodeError, ValueError):
                    meta[key.strip()] = raw_value.strip()
            body = "\n".join(lines[end + 1 :]).lstrip("\n")
    return EntityPage(path=path, meta=meta, body=body)


def _render_page(meta: dict[str, Any], body: str) -> str:
    lines = [_FRONTMATTER_MARKER]
    for key, value in meta.items():
        lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    lines.append(_FRONTMATTER_MARKER)
    rendered_body = body.rstrip("\n")
    return "\n".join(lines) + ("\n\n" + rendered_body + "\n" if rendered_body else "\n")


class EntityStore:
    """Filesystem-backed entity registry under ``knowledge/wiki``."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else KNOWLEDGE_ROOT
        self._lock = threading.Lock()

    @property
    def events_dir(self) -> Path:
        return self.root / "wiki" / "events"

    @property
    def companies_dir(self) -> Path:
        return self.root / "wiki" / "companies"

    # ------------------------------------------------------------------ pages

    def _pages(self, directory: Path) -> list[EntityPage]:
        if not directory.exists():
            return []
        pages = []
        for path in sorted(directory.glob("*.md"), key=lambda p: p.stat().st_mtime):
            try:
                pages.append(_parse_page(path))
            except OSError:
                continue
        return pages

    def _write_page(self, directory: Path, meta: dict[str, Any], body: str) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{meta['id']}.md"
        path.write_text(_render_page(meta, body), encoding="utf-8")
        return path

    @staticmethod
    def _aliases(page: EntityPage) -> list[str]:
        raw = page.meta.get("aliases")
        return [str(item) for item in raw] if isinstance(raw, list) else []

    def _find_by_alias(self, directory: Path, text: str) -> EntityPage | None:
        wanted = normalize_alias(text)
        if not wanted:
            return None
        for page in self._pages(directory):
            for alias in self._aliases(page):
                if normalize_alias(alias) == wanted:
                    return page
        return None

    def _unique_id(self, directory: Path, base: str) -> str:
        candidate = base
        suffix = 2
        while (directory / f"{candidate}.md").exists():
            candidate = f"{base}-{suffix}"
            suffix += 1
        return candidate

    # ----------------------------------------------------------------- events

    def has_events(self) -> bool:
        return any(self.events_dir.glob("*.md")) if self.events_dir.exists() else False

    def resolve_event_exact(self, event_text: str) -> EventResolution | None:
        """Alias-only lookup. Zero LLM calls; None when the event is unknown."""
        page = self._find_by_alias(self.events_dir, event_text)
        if page is None:
            return None
        return EventResolution(
            event_id=page.entity_id,
            canonical=str(page.meta.get("canonical", event_text)),
            via="exact",
        )

    def resolve_event(
        self,
        event_text: str,
        matcher: Callable[[str, list[str]], int] | None = None,
        candidate_limit: int = 20,
        monitor_callback: Callable[[str], None] | None = None,
    ) -> EventResolution:
        """Resolve an event prompt to its entity, recording the verdict permanently.

        1. Exact alias match across all event pages — zero calls.
        2. Otherwise ask ``matcher`` once against recent canonical texts; a match
           is written back as a new alias, so this question is never asked again
           for this phrasing (fixes the intra-run canonicalization split).
        3. Otherwise create a new event page with the text as canonical.
        """
        event_text = event_text.strip()
        with self._lock:
            exact = self.resolve_event_exact(event_text)
            if exact is not None:
                return exact

            pages = self._pages(self.events_dir)
            if matcher is not None and pages:
                candidates = pages[-candidate_limit:]
                candidate_texts = [str(p.meta.get("canonical", p.entity_id)) for p in candidates]
                index = matcher(event_text, candidate_texts)
                if 0 <= index < len(candidates):
                    page = candidates[index]
                    aliases = self._aliases(page)
                    aliases.append(event_text)
                    page.meta["aliases"] = aliases
                    self._write_page(self.events_dir, page.meta, page.body)
                    canonical = str(page.meta.get("canonical", candidate_texts[index]))
                    if monitor_callback:
                        monitor_callback(
                            f"[wiki] event alias recorded: '{event_text[:60]}' -> {page.entity_id}\n"
                        )
                    return EventResolution(
                        event_id=page.entity_id,
                        canonical=canonical,
                        via="similarity",
                        matched_from=event_text,
                    )

            entity_id = self._unique_id(self.events_dir, _slugify(event_text))
            meta = {
                "id": entity_id,
                "type": "event",
                "canonical": event_text,
                "aliases": [event_text],
                "first_seen": _now_date(),
            }
            body = f"# {event_text}\n"
            self._write_page(self.events_dir, meta, body)
            if monitor_callback:
                monitor_callback(f"[wiki] new event page: {entity_id}\n")
            return EventResolution(event_id=entity_id, canonical=event_text, is_new=True, via="new")

    # -------------------------------------------------------------- companies

    def resolve_company(self, name: str) -> CompanyResolution:
        """Resolve a company name to its entity, creating the page on first sight."""
        name = name.strip()
        with self._lock:
            page = self._find_by_alias(self.companies_dir, name)
            if page is not None:
                return CompanyResolution(
                    company_id=page.entity_id,
                    canonical=str(page.meta.get("canonical", name)),
                )
            entity_id = self._unique_id(self.companies_dir, _slugify(name))
            meta = {
                "id": entity_id,
                "type": "company",
                "canonical": name,
                "aliases": [name],
                "first_seen": _now_date(),
            }
            body = f"# {name}\n"
            self._write_page(self.companies_dir, meta, body)
            return CompanyResolution(company_id=entity_id, canonical=name, is_new=True)

    def add_company_alias(self, company_id: str, alias: str) -> None:
        path = self.companies_dir / f"{company_id}.md"
        if not path.exists():
            return
        with self._lock:
            page = _parse_page(path)
            aliases = self._aliases(page)
            if normalize_alias(alias) in {normalize_alias(a) for a in aliases}:
                return
            aliases.append(alias.strip())
            page.meta["aliases"] = aliases
            self._write_page(self.companies_dir, page.meta, page.body)

    def ingest_company_profile(self, company_id: str, profile: Any) -> Path | None:
        """Deterministically fold a freshly researched profile into the page.

        Code-written (never LLM-written) so accumulated knowledge cannot drift:
        the profile section is replaced with the latest snapshot and a one-line
        observation is appended to the log. Older log lines are preserved.
        """
        path = self.companies_dir / f"{company_id}.md"
        if not path.exists():
            return None
        with self._lock:
            page = _parse_page(path)
            today = _now_date()
            page.meta["as_of"] = today

            lines = [f"## 프로필 (as of {today})", ""]

            def add(label: str, value: Any) -> None:
                if isinstance(value, list):
                    value = [str(item) for item in value if str(item).strip()]
                    if value:
                        lines.append(f"- **{label}**: " + "; ".join(value))
                elif value is not None and str(value).strip():
                    lines.append(f"- **{label}**: {value}")

            add("사업 모델", getattr(profile, "business_model", ""))
            add("주요 제품", getattr(profile, "major_products", []))
            add("주요 고객", getattr(profile, "major_customers", []))
            add("공급망 의존", getattr(profile, "supply_chain_dependencies", []))
            add("시장 지위", getattr(profile, "market_position", None))
            add("점유율 추정", getattr(profile, "market_share_estimate", ""))
            add("가격 결정력", getattr(profile, "pricing_power", None))
            add("병목 장악", getattr(profile, "supply_chain_leverage", ""))
            add("경영 기질", getattr(profile, "management_stance", ""))
            add("위기 대응 이력", getattr(profile, "crisis_track_record", []))
            add("전략 우선순위", getattr(profile, "strategic_priorities", []))
            profile_section = "\n".join(lines)

            body = page.body
            pattern = re.compile(r"^## 프로필 \(as of [^)]*\)\n(?:.*?)(?=^## |\Z)", re.M | re.S)
            if pattern.search(body):
                body = pattern.sub(profile_section + "\n\n", body, count=1).rstrip("\n") + "\n"
            else:
                body = body.rstrip("\n") + "\n\n" + profile_section + "\n"

            log_line = f"- {today}: 프로필 재조사 반영"
            log_header = "## 관찰 기록"
            if log_header in body:
                body = body.rstrip("\n") + f"\n{log_line}\n"
            else:
                body = body.rstrip("\n") + f"\n\n{log_header}\n{log_line}\n"

            return self._write_page(self.companies_dir, page.meta, body)

    def company_knowledge(self, company_id: str, cap_chars: int = 2400) -> str:
        """Accumulated knowledge body for prompt injection, length-capped."""
        path = self.companies_dir / f"{company_id}.md"
        if not path.exists():
            return ""
        page = _parse_page(path)
        body = page.body.strip()
        if len(body) <= cap_chars:
            return body
        return body[:cap_chars].rsplit("\n", 1)[0]
