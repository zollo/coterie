"""Import a Notion movie tracker (like "Brittany & Joe Movie Tracker") into a party.

Three ways in, all normalized to one row dict per Notion page ({property name: value}):

* a CSV from Notion's *Export → Markdown & CSV*,
* JSON: `{"rows": [...]}` / a list of row dicts, or a raw Notion API query response
  (`{"results": [page, ...]}`),
* straight from the Notion API with NOTION_TOKEN (an internal integration shared with
  the database).

How columns map (names are matched loosely, so similar trackers work too):

* Title / Name -> title; Type ("Movie", "TV Series") -> kind; Season ("Season 2") -> season.
* Status: ✅ watched, ❌ abandoned (didn't finish), ⏹️ queued (the deck). An empty status
  means watched when someone rated it, otherwise it goes on the deck.
* "<Name>'s Rating" columns -> one rater each, mapped to a party member by name (or the
  mapping you pass); unknown raters become placeholder members a real account can claim.
* Service, Tags, Year, Duration (minutes), Watched Date, Release Date, Notes.

Re-running an import updates the same entries (matched by Notion page id, else by title,
type and season) instead of duplicating them.
"""
from __future__ import annotations

import csv
import io
import json
import re
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx2
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import Invalid, TooLarge, Upstream
from app.models.party import (
    Entry,
    EntryKind,
    EntryStatus,
    MemberRole,
    Party,
    PartyMember,
    Rating,
)
from app.schemas.party import ImportRater, ImportSummary
from app.services import entry_service, party_service, server_settings
from app.services.catalog import normalize_service

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"

# Tests swap in an httpx2.MockTransport.
transport: httpx2.AsyncBaseTransport | None = None

_RATER_RE = re.compile(r"^\s*(?P<name>.+?)\s*(?:[’'`]s?)?\s+(?:rating|score)\s*$", re.I)
_SEASON_RE = re.compile(r"(\d+)")
_ID_RE = re.compile(r"([0-9a-f]{32})", re.I)

Row = dict[str, Any]


# ---------------------------------------------------------------------- parsing


def _norm(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.casefold())


def _pick(row: Row, *names: str) -> Any:
    wanted = {_norm(n) for n in names}
    for key, value in row.items():
        if _norm(key) in wanted:
            return value
    return None


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(_text(v) for v in value)
    return str(value).strip()


def _score(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    if d.is_nan():
        return None
    return min(max(d, Decimal(0)), Decimal(10)).quantize(Decimal("0.1"))


def _int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(str(value).strip()))
    except ValueError:
        return None


_DATE_FORMATS = (
    "%Y-%m-%d",
    "%B %d, %Y",
    "%b %d, %Y",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%B %d, %Y %I:%M %p",
    "%b %d, %Y %I:%M %p",
    "%m/%d/%Y %I:%M %p",
)


def _date(value: Any) -> date | None:
    s = _text(value)
    if not s:
        return None
    s = s.split(" → ")[0].strip()  # Notion CSV date ranges
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _tags(value: Any) -> list[str]:
    if isinstance(value, list):
        items = [_text(v) for v in value]
    else:
        items = [t.strip() for t in _text(value).split(",")]
    return [t[:40] for t in items if t][:20]


def _kind(value: Any) -> EntryKind:
    v = _text(value).casefold()
    if any(w in v for w in ("tv", "series", "show", "season", "episode")):
        return EntryKind.tv
    return EntryKind.movie


def _status(value: Any) -> EntryStatus | None:
    v = _text(value).casefold()
    if not v:
        return None
    if "✅" in v or v in {"watched", "done", "seen", "finished", "complete", "completed"}:
        return EntryStatus.watched
    if "❌" in v or v in {"abandoned", "dnf", "didn't finish", "did not finish", "dropped"}:
        return EntryStatus.abandoned
    if "⏹" in v or v in {"queued", "queue", "deck", "to watch", "watchlist", "not started",
                          "up next", "planned"}:
        return EntryStatus.deck
    return None


def _notion_value(prop: dict) -> Any:
    """A Notion API property value, flattened."""
    kind = prop.get("type")
    v = prop.get(kind)
    if kind in ("title", "rich_text"):
        return "".join(part.get("plain_text", "") for part in v or [])
    if kind == "number":
        return v
    if kind in ("select", "status"):
        return v.get("name") if v else None
    if kind == "multi_select":
        return [o.get("name") for o in v or []]
    if kind == "date":
        return v.get("start") if v else None
    if kind in ("created_time", "last_edited_time", "url", "email", "phone_number", "checkbox"):
        return v
    if kind == "formula":
        return (v or {}).get((v or {}).get("type"))
    return None


def _from_notion_pages(pages: list[dict]) -> list[Row]:
    rows: list[Row] = []
    for page in pages:
        if page.get("object") not in (None, "page") or page.get("archived") or page.get(
            "in_trash"
        ):
            continue
        row: Row = {"id": page.get("id")}
        for name, prop in (page.get("properties") or {}).items():
            row[name] = _notion_value(prop)
        rows.append(row)
    return rows


def parse_file(data: bytes, filename: str = "") -> list[Row]:
    """Rows from a Notion CSV export or a JSON file."""
    if len(data) > settings.max_import_bytes:
        raise TooLarge(f"Import files can be at most {settings.max_import_kb} KB")
    text = data.decode("utf-8-sig", errors="replace")
    stripped = text.lstrip()
    if filename.lower().endswith(".json") or stripped.startswith(("{", "[")):
        try:
            doc = json.loads(text)
        except ValueError:
            raise Invalid("That JSON file couldn't be read") from None
        if isinstance(doc, dict) and isinstance(doc.get("results"), list):
            return _from_notion_pages(doc["results"])
        rows = doc.get("rows") if isinstance(doc, dict) else doc
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise Invalid('Expected {"rows": [...]}, a list of rows, or a Notion API response')
        if rows and "properties" in rows[0]:
            return _from_notion_pages(rows)
        return rows
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise Invalid("That CSV file is empty")
    return [dict(r) for r in reader]


async def fetch_notion(database_id: str) -> list[Row]:
    token = server_settings.current().notion_token
    if not token:
        raise Invalid("The server has no Notion token: export the database as CSV and upload it")
    m = _ID_RE.search(database_id.replace("-", ""))
    if not m:
        raise Invalid("That doesn't look like a Notion database id or link")
    db_id = m.group(1)
    pages: list[dict] = []
    cursor: str | None = None
    async with httpx2.AsyncClient(
        base_url=NOTION_API,
        timeout=httpx2.Timeout(20.0),
        transport=transport,
        headers={"Authorization": f"Bearer {token}", "Notion-Version": NOTION_VERSION},
    ) as client:
        for _ in range(100):  # 100 pages x 100 rows is plenty
            body: dict[str, Any] = {"page_size": 100}
            if cursor:
                body["start_cursor"] = cursor
            try:
                resp = await client.post(f"/databases/{db_id}/query", json=body)
            except httpx2.HTTPError as exc:
                raise Upstream(f"Couldn't reach Notion ({type(exc).__name__})") from None
            if resp.status_code in (401, 403, 404):
                raise Upstream(
                    "Notion refused: share the database with the integration behind NOTION_TOKEN"
                )
            if resp.status_code >= 400:
                raise Upstream(f"Notion answered {resp.status_code}")
            doc = resp.json()
            pages.extend(doc.get("results", []))
            if not doc.get("has_more"):
                break
            cursor = doc.get("next_cursor")
    return _from_notion_pages(pages)


# ---------------------------------------------------------------------- import


def rater_columns(rows: list[Row]) -> list[tuple[str, str]]:
    """(column, rater name) for every "<Name>'s Rating"-style column."""
    seen: dict[str, str] = {}
    for row in rows:
        for key in row:
            if key in seen:
                continue
            m = _RATER_RE.match(key)
            if m and _norm(m.group("name")) not in {"my", "our", "imdb", "rt", "average", "avg"}:
                seen[key] = m.group("name").strip()
    return list(seen.items())


def _match_member(name: str, members: list[PartyMember]) -> PartyMember | None:
    n = _norm(name)
    candidates = [m for m in members if m.role != MemberRole.guest]
    for m in candidates:
        if _norm(m.display_name) == n:
            return m
    for m in candidates:  # "Joe" matches "Joe Zollo"
        first = m.display_name.split()[0] if m.display_name.split() else ""
        if _norm(first) == n:
            return m
    for m in candidates:  # ...or an email like joe@example.com
        if m.user is not None and _norm(m.user.email.split("@")[0]) == n:
            return m
    return None


def _external_id(row: Row) -> str | None:
    raw = row.get("id") or row.get("url") or row.get("URL")
    if not raw:
        return None
    m = _ID_RE.search(str(raw).replace("-", ""))
    return f"notion:{m.group(1).lower()}" if m else None


async def run_import(
    db: AsyncSession,
    party: Party,
    me: PartyMember,
    rows: list[Row],
    *,
    raters: dict[str, uuid.UUID] | None = None,
    dry_run: bool = False,
) -> ImportSummary:
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    raters = raters or {}
    members = list(
        (
            await db.execute(
                select(PartyMember)
                .options(selectinload(PartyMember.user))
                .where(PartyMember.party_id == party.id)
            )
        ).scalars()
    )
    by_id = {m.id: m for m in members}
    warnings: list[str] = []
    placeholders: list[str] = []

    columns = rater_columns(rows)
    column_member: dict[str, PartyMember | None] = {}
    rater_out: list[ImportRater] = []
    for column, name in columns:
        member: PartyMember | None = None
        if column in raters:
            member = by_id.get(raters[column])
            if member is None:
                raise Invalid(f"Rater {column!r} is mapped to someone who isn't in this party")
        else:
            member = _match_member(name, members)
        if member is None and not dry_run:
            member = PartyMember(party_id=party.id, display_name=name[:80], role=MemberRole.member)
            db.add(member)
            await db.flush()
            members.append(member)
            placeholders.append(name)
        column_member[column] = member
        rater_out.append(
            ImportRater(column=column, name=name, member_id=member.id if member else None)
        )
    if not columns:
        warnings.append("No rating columns found (looked for “<Name>’s Rating”)")

    existing = await entry_service.list_entries(db, party)
    by_external = {e.external_id: e for e in existing if e.external_id}
    by_key = {(e.kind, entry_service.title_key(e.title), e.season): e for e in existing}

    created = updated = skipped = 0
    by_status: dict[str, int] = {}
    for i, row in enumerate(rows, start=1):
        title = _text(_pick(row, "Title", "Name", "Movie", "Show"))
        if not title:
            skipped += 1
            continue
        kind = _kind(_pick(row, "Type", "Kind", "Format"))
        season = None
        if kind == EntryKind.tv:
            m = _SEASON_RE.search(_text(_pick(row, "Season")))
            season = int(m.group(1)) if m else None
            if season is None and not party.allow_series_ratings:
                season = 1
                warnings.append(f"Row {i} ({title}): no season given, imported as season 1")

        scores: dict[str, Decimal] = {}
        for column, _name in columns:
            s = _score(row.get(column))
            if s is not None:
                scores[column] = s
        status = _status(_pick(row, "Status", "State"))
        if status is None:
            # Notion rows with no status and only 0 placeholders are still to watch.
            rated = any(s > 0 for s in scores.values())
            status = EntryStatus.watched if rated else EntryStatus.deck
        if status == EntryStatus.deck:
            scores = {}  # nothing to rank yet
        by_status[status.value] = by_status.get(status.value, 0) + 1

        year_text = _text(_pick(row, "Year"))
        year = int(year_text) if re.fullmatch(r"\d{4}", year_text) else None
        fields: dict[str, Any] = {
            "kind": kind,
            "title": title[:300],
            "season": season,
            "status": status,
            "year": year,
            "service": normalize_service(_text(_pick(row, "Service", "Platform", "Where"))),
            "tags": _tags(_pick(row, "Tags", "Genre", "Genres")),
            "runtime_minutes": _int(_pick(row, "Duration", "Runtime", "Length")),
            "release_date": _date(_pick(row, "Release Date", "Released")),
            "watched_on": _date(_pick(row, "Watched Date", "Date Watched", "Watched"))
            or (_date(_pick(row, "Date")) if status == EntryStatus.watched else None),
            "notes": _text(_pick(row, "Notes", "Comments"))[:5000],
        }
        if fields["runtime_minutes"] is not None and not 0 < fields["runtime_minutes"] <= 1000:
            fields["runtime_minutes"] = None
        external_id = _external_id(row)
        entry = by_external.get(external_id) if external_id else None
        if entry is None:
            entry = by_key.get((kind, entry_service.title_key(title), season))

        if dry_run:
            if entry is None:
                created += 1
            else:
                updated += 1
            continue

        if entry is None:
            entry = Entry(
                party_id=party.id,
                added_by_id=party_service.author_id(me),
                external_id=external_id,
                **fields,
            )
            entry.ratings = []
            entry.votes = []
            db.add(entry)
            created += 1
        else:
            for key, value in fields.items():
                if value is None and key not in ("status",):
                    continue  # keep what's there
                setattr(entry, key, value)
            if external_id and not entry.external_id:
                entry.external_id = external_id
            if status != EntryStatus.deck:
                entry.votes.clear()
            updated += 1
        await db.flush()
        by_key[(kind, entry_service.title_key(title), season)] = entry
        if external_id:
            by_external[external_id] = entry

        for column, score in scores.items():
            member = column_member.get(column)
            if member is None:
                continue
            current = next((r for r in entry.ratings if r.member_id == member.id), None)
            if current is not None:
                current.score = score
            else:
                entry.ratings.append(Rating(entry_id=entry.id, member_id=member.id, score=score))

    if not dry_run:
        await db.commit()
    return ImportSummary(
        dry_run=dry_run,
        rows=len(rows),
        created=created,
        updated=updated,
        skipped=skipped,
        by_status=by_status,
        raters=rater_out,
        placeholders_created=placeholders,
        warnings=warnings[:50],
    )
