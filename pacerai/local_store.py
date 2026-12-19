"""Local Garmin facts + coaching notes under .coaching_plans/<user>/.

Two concerns kept separate:
  - `facts_from_*` / `sync_facts`: pure code, no AI. Safe to run unattended.
  - `push_coaching_note` / `read_coaching_notes`: storage for AI-authored
    interpretations. The AI work happens elsewhere — this module just
    persists/retrieves the text.

Layout (gitignored):
  .coaching_plans/<user>/facts/YYYY-MM-DD.json
  .coaching_plans/<user>/notes/<id>.md

Rows stay sparse (user, date, source, metric_key, metric_value/text) so new
metric types never require a schema migration.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from garminconnect import GarminConnectTooManyRequestsError

from pacerai.auth import get_garmin_client, persist_token

_IDENT_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NOTE_FILE_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def plans_root() -> Path:
    """Directory that holds every athlete's local coaching files."""
    override = os.environ.get("PACERAI_PLANS_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return (_PROJECT_ROOT / ".coaching_plans").resolve()


def validate_user(user: str) -> str:
    """Reject names that could escape .coaching_plans/ or the token store."""
    if not isinstance(user, str) or not _IDENT_RE.fullmatch(user):
        raise ValueError("Invalid user")
    if user in {".", ".."}:
        raise ValueError("Invalid user")
    return user


def validate_date(value: str, name: str = "date") -> str:
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
        raise ValueError(f"Invalid {name}")
    return value


def validate_source(value: str) -> str:
    if not isinstance(value, str) or not _IDENT_RE.fullmatch(value):
        raise ValueError("Invalid source")
    return value


def _safe_join(root: Path, *parts: str) -> Path:
    """Join under root and refuse any path that resolves outside it."""
    root = root.resolve()
    candidate = root.joinpath(*parts).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("Path escapes the coaching plans directory") from exc
    return candidate


def user_dir(user: str) -> Path:
    user = validate_user(user)
    return _safe_join(plans_root(), user)


def facts_dir(user: str) -> Path:
    return _safe_join(user_dir(user), "facts")


def notes_dir(user: str) -> Path:
    return _safe_join(user_dir(user), "notes")


def _ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_json(path: Path, payload) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str) + "\n")
    tmp.replace(path)


def _read_json(path: Path):
    return json.loads(path.read_text())


def _with_retry(fn, *args, retries=3, base_delay=20, **kwargs):
    """Retry on Garmin 429s with exponential backoff (20s, 40s, 80s)."""
    for attempt in range(retries):
        try:
            return fn(*args, **kwargs)
        except GarminConnectTooManyRequestsError:
            if attempt == retries - 1:
                raise
            time.sleep(base_delay * (2 ** attempt))


# ─── Fact extraction (pure, no network) ─────────────────────────────────────

def _row(user, fact_date, source, metric_key, *, source_id="", value=None, text=None, metadata=None):
    return {
        "user_name": user,
        "fact_date": fact_date,
        "source": source,
        "source_id": source_id,
        "metric_key": metric_key,
        "metric_value": value,
        "metric_text": text,
        "metadata": metadata,
    }


def facts_from_activity(user: str, a: dict) -> list[dict]:
    fact_date = (a.get("startTimeLocal") or "")[:10]
    if not fact_date:
        return []
    source_id = str(a.get("activityId")) if a.get("activityId") is not None else ""
    avg_speed = a.get("averageSpeed") or 0
    numeric = {
        "distance_km": round((a.get("distance") or 0) / 1000, 2),
        "duration_min": round((a.get("duration") or 0) / 60, 1),
        "avg_hr": a.get("averageHR"),
        "avg_speed_ms": avg_speed or None,
        "calories": a.get("calories"),
    }
    rows = [
        _row(user, fact_date, "activity", k, source_id=source_id, value=v)
        for k, v in numeric.items()
        if v is not None
    ]
    text_fields = {
        "activity_type": (a.get("activityType") or {}).get("typeKey"),
        "activity_name": a.get("activityName"),
    }
    rows += [
        _row(user, fact_date, "activity", k, source_id=source_id, text=v)
        for k, v in text_fields.items()
        if v
    ]
    return rows


def facts_from_sleep(user: str, fact_date: str, data: dict) -> list[dict]:
    daily = data.get("dailySleepDTO") or {}
    numeric = {
        "duration_sec": daily.get("sleepTimeSeconds"),
        "deep_sec": daily.get("deepSleepSeconds"),
        "light_sec": daily.get("lightSleepSeconds"),
        "rem_sec": daily.get("remSleepSeconds"),
        "awake_sec": daily.get("awakeSleepSeconds"),
        "avg_spo2": data.get("averageSpO2Value"),
    }
    scores = daily.get("sleepScores")
    if isinstance(scores, dict):
        overall = (scores.get("overall") or {}).get("value")
        if overall is not None:
            numeric["sleep_score"] = overall
    return [
        _row(user, fact_date, "sleep", k, value=v)
        for k, v in numeric.items()
        if v is not None
    ]


def facts_from_hrv(user: str, fact_date: str, data: dict) -> list[dict]:
    summary = data.get("hrvSummary") or {}
    numeric = {
        "last_night_avg": summary.get("lastNightAvg"),
        "weekly_avg": summary.get("weeklyAvg"),
        "last_night_5min_high": summary.get("lastNight5MinHigh"),
    }
    rows = [
        _row(user, fact_date, "hrv", k, value=v)
        for k, v in numeric.items()
        if v is not None
    ]
    if summary.get("status"):
        rows.append(_row(user, fact_date, "hrv", "status", text=summary["status"]))
    return rows


def facts_from_stats(user: str, fact_date: str, data: dict) -> list[dict]:
    numeric = {
        "total_steps": data.get("totalSteps"),
        "total_distance_m": data.get("totalDistanceMeters"),
        "active_calories": data.get("activeKilocalories"),
        "resting_calories": data.get("bmrKilocalories"),
        "avg_hr": data.get("averageHeartRate"),
        "resting_hr": data.get("restingHeartRate"),
        "stress_avg": data.get("averageStressLevel"),
        "body_battery_charged": data.get("bodyBatteryChargedValue"),
        "body_battery_drained": data.get("bodyBatteryDrainedValue"),
    }
    return [
        _row(user, fact_date, "stats", k, value=v)
        for k, v in numeric.items()
        if v is not None
    ]


def facts_from_body_battery(user: str, entry: dict) -> list[dict]:
    fact_date = entry.get("date")
    if not fact_date:
        return []
    numeric = {"charged": entry.get("charged"), "drained": entry.get("drained")}
    return [
        _row(user, fact_date, "body_battery", k, value=v)
        for k, v in numeric.items()
        if v is not None
    ]


def facts_from_weight(user: str, summary: dict) -> list[dict]:
    fact_date = summary.get("summaryDate")
    latest = summary.get("latestWeight") or {}
    if not fact_date or latest.get("weight") is None:
        return []
    numeric = {
        "weight_kg": round(latest["weight"] / 1000, 2),
        "bmi": latest.get("bmi"),
        "body_fat_pct": latest.get("bodyFat"),
    }
    return [
        _row(user, fact_date, "weight", k, value=v)
        for k, v in numeric.items()
        if v is not None
    ]


def facts_from_training_status(user: str, fact_date: str, data: dict) -> list[dict]:
    vo2max = ((data.get("mostRecentVO2Max") or {}).get("generic") or {})
    rows = []
    if vo2max.get("vo2MaxValue") is not None:
        rows.append(_row(user, fact_date, "training_status", "vo2max", value=vo2max["vo2MaxValue"]))
    return rows


def _date_range(days: int) -> list[str]:
    today = date.today()
    return [(today - timedelta(days=i)).isoformat() for i in range(days)]


def sync_facts(user: str, days: int = 7) -> list[dict]:
    """Fetch recent Garmin data and flatten it into fact rows. No AI, no writes."""
    user = validate_user(user)
    garmin = get_garmin_client(user)
    dates = _date_range(days)
    start, end = dates[-1], dates[0]

    rows: list[dict] = []

    for a in _with_retry(garmin.get_activities_by_date, start, end):
        rows += facts_from_activity(user, a)

    for d in dates:
        try:
            rows += facts_from_sleep(user, d, _with_retry(garmin.get_sleep_data, d))
        except Exception:
            pass
        try:
            rows += facts_from_hrv(user, d, _with_retry(garmin.get_hrv_data, d))
        except Exception:
            pass
        try:
            rows += facts_from_stats(user, d, _with_retry(garmin.get_stats, d))
        except Exception:
            pass
        try:
            rows += facts_from_training_status(user, d, _with_retry(garmin.get_training_status, d))
        except Exception:
            pass

    try:
        for entry in _with_retry(garmin.get_body_battery, start, end):
            rows += facts_from_body_battery(user, entry)
    except Exception:
        pass

    try:
        weigh_ins = _with_retry(garmin.get_weigh_ins, start, end)
        for summary in (weigh_ins or {}).get("dailyWeightSummaries", []):
            rows += facts_from_weight(user, summary)
    except Exception:
        pass

    persist_token(user, garmin)
    return rows


def _fact_key(row: dict) -> tuple:
    return (
        row.get("fact_date"),
        row.get("source"),
        row.get("source_id") or "",
        row.get("metric_key"),
    )


def save_facts(user: str, rows: list[dict]) -> int:
    """Upsert fact rows into per-date JSON files. Returns the number of rows written."""
    user = validate_user(user)
    directory = _ensure_dir(facts_dir(user))
    by_date: dict[str, list[dict]] = {}
    for row in rows:
        fact_date = validate_date(str(row.get("fact_date") or ""), "fact_date")
        by_date.setdefault(fact_date, []).append(row)

    written = 0
    for fact_date, new_rows in by_date.items():
        path = _safe_join(directory, f"{fact_date}.json")
        existing = []
        if path.is_file():
            payload = _read_json(path)
            existing = payload.get("facts") if isinstance(payload, dict) else payload
            if not isinstance(existing, list):
                existing = []
        merged = {_fact_key(r): r for r in existing if isinstance(r, dict)}
        for row in new_rows:
            merged[_fact_key(row)] = row
            written += 1
        facts = sorted(
            merged.values(),
            key=lambda r: (r.get("source") or "", r.get("source_id") or "", r.get("metric_key") or ""),
        )
        _write_json(path, {"user": user, "date": fact_date, "facts": facts})
    return written


def _iter_fact_files(user: str) -> list[Path]:
    directory = facts_dir(user)
    if not directory.is_dir():
        return []
    files = []
    for path in sorted(directory.glob("*.json")):
        if path.name.endswith(".tmp"):
            continue
        _safe_join(directory, path.name)
        files.append(path)
    return files


def last_synced_date(user: str) -> str | None:
    """Most recent fact_date stored for this user, or None if never synced."""
    user = validate_user(user)
    dates = []
    for path in _iter_fact_files(user):
        stem = path.stem
        if _DATE_RE.fullmatch(stem):
            dates.append(stem)
            continue
        try:
            payload = _read_json(path)
        except (OSError, json.JSONDecodeError):
            continue
        rows = payload.get("facts") if isinstance(payload, dict) else payload
        if isinstance(rows, list):
            for row in rows:
                fact_date = (row or {}).get("fact_date") if isinstance(row, dict) else None
                if isinstance(fact_date, str) and _DATE_RE.fullmatch(fact_date):
                    dates.append(fact_date)
    return max(dates) if dates else None


def read_facts(user: str, start: str, end: str, source: str | None = None) -> list[dict]:
    user = validate_user(user)
    start = validate_date(start, "start")
    end = validate_date(end, "end")
    if source:
        source = validate_source(source)
    rows: list[dict] = []
    for path in _iter_fact_files(user):
        try:
            payload = _read_json(path)
        except (OSError, json.JSONDecodeError):
            continue
        facts = payload.get("facts") if isinstance(payload, dict) else payload
        if not isinstance(facts, list):
            continue
        for row in facts:
            if not isinstance(row, dict):
                continue
            fact_date = row.get("fact_date") or ""
            if not (start <= fact_date <= end):
                continue
            if source and row.get("source") != source:
                continue
            rows.append(row)
    rows.sort(key=lambda r: (r.get("fact_date") or "", r.get("source") or "", r.get("metric_key") or ""))
    return rows


def _slug(text: str | None) -> str:
    raw = (text or "note").strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return (slug or "note")[:40]


def _note_filename(note_date: str, title: str | None) -> str:
    stamp = datetime.now(timezone.utc).strftime("%H%M%S")
    name = f"{note_date}-{stamp}-{_slug(title)}.md"
    if not _NOTE_FILE_RE.fullmatch(name):
        raise ValueError("Invalid note filename")
    return name


def _frontmatter(meta: dict) -> str:
    lines = ["---"]
    for key in (
        "user_name",
        "note_date",
        "period_start",
        "period_end",
        "title",
        "tags",
        "status",
        "generated_by",
        "id",
    ):
        value = meta.get(key)
        if value is None or value == "":
            continue
        if isinstance(value, list):
            rendered = ", ".join(str(v) for v in value)
        else:
            rendered = str(value).replace("\n", " ")
        lines.append(f"{key}: {rendered}")
    lines.append("---")
    return "\n".join(lines)


def _parse_note(path: Path) -> dict:
    text = path.read_text()
    meta: dict = {"id": path.stem, "path": str(path.name)}
    body = text
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            raw_meta = text[4:end]
            body = text[end + 5 :]
            for line in raw_meta.splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                key = key.strip()
                value = value.strip()
                if key == "tags":
                    meta[key] = [part.strip() for part in value.split(",") if part.strip()]
                else:
                    meta[key] = value
    meta.setdefault("note_date", path.name[:10] if _DATE_RE.fullmatch(path.name[:10]) else None)
    meta["body"] = body.strip()
    return meta


def push_coaching_note(
    user: str,
    note_date: str,
    body: str,
    *,
    period_start: str | None = None,
    period_end: str | None = None,
    title: str | None = None,
    tags: list[str] | None = None,
    status: str = "final",
    generated_by: str = "claude-interactive",
) -> dict:
    user = validate_user(user)
    note_date = validate_date(note_date, "note_date")
    if period_start:
        period_start = validate_date(period_start, "period_start")
    if period_end:
        period_end = validate_date(period_end, "period_end")
    directory = _ensure_dir(notes_dir(user))
    filename = _note_filename(note_date, title)
    path = _safe_join(directory, filename)
    note_id = path.stem
    record = {
        "id": note_id,
        "user_name": user,
        "note_date": note_date,
        "period_start": period_start,
        "period_end": period_end,
        "title": title,
        "body": body,
        "tags": tags,
        "status": status,
        "generated_by": generated_by,
        "path": f"notes/{filename}",
    }
    path.write_text(_frontmatter(record) + "\n\n" + (body or "").rstrip() + "\n")
    return record


def read_coaching_notes(user: str, start: str, end: str) -> list[dict]:
    user = validate_user(user)
    start = validate_date(start, "start")
    end = validate_date(end, "end")
    directory = notes_dir(user)
    if not directory.is_dir():
        return []
    notes = []
    for path in sorted(directory.glob("*.md")):
        _safe_join(directory, path.name)
        note = _parse_note(path)
        note_date = note.get("note_date") or ""
        if start <= note_date <= end:
            notes.append(note)
    notes.sort(key=lambda n: (n.get("note_date") or "", n.get("id") or ""))
    return notes
