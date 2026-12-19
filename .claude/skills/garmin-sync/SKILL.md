---
name: garmin-sync
description: Read and write Garmin facts + coaching notes in local files so coaching sessions have memory across time. Use at the start of a coaching session to load prior context, and after producing an interpretation/recommendation to persist it.
---

## What this skill does

Pacerai stores two kinds of data on disk under `.coaching_plans/<user>/`, kept deliberately separate:

- **Facts** (`facts/YYYY-MM-DD.json`) — raw Garmin data (activities, sleep, HRV, stats, body battery, training status, weight), flattened into sparse `(user, date, source, metric_key, value)` rows. Pure code transformation, **no AI involved**.
- **Coaching notes** (`notes/*.md`) — dated interpretations/recommendations. **Always AI-authored** — the agent reads the facts, reasons about them, writes the note. The sync commands themselves never generate interpretation text.

## When to use

- **Start of a coaching session / check-in**: before answering, pull recent context instead of (or alongside) live Garmin queries.
- **After writing a coaching interpretation, recommendation, or check-in summary**: persist it so the next session doesn't start cold.
- **Periodically (or when data looks stale)**: sync facts so `read-facts` has current data.

## Commands

All run via `uv run pacerai [--user <name>] <command>`. Output is JSON: `{"status":"ok","data":...}`.

```bash
# Deterministic, no AI — pull recent Garmin data into local fact files
uv run pacerai sync-facts --days 7
uv run pacerai sync-facts --days 7 --dry-run     # inspect rows without writing

# Read facts back
uv run pacerai read-facts --start 2026-04-01 --end 2026-04-07
uv run pacerai read-facts --start 2026-04-01 --end 2026-04-07 --source sleep

# Persist an interpretation you just wrote
uv run pacerai push-coaching-note --date 2026-04-07 \
  --title "Week check-in" \
  --body "Aerobic HR trending down at same pace — good sign. Sleep debt building, ease Thursday's intervals." \
  --tags recovery,pacing

# Read back prior coaching context
uv run pacerai read-coaching-notes --start 2026-04-01 --end 2026-04-07

# Most recent synced date (used by the daily job's dedup check)
uv run pacerai last-synced
```

`--body` also accepts `@filepath` for longer notes.

Default `--user` is `me`. `.coaching_plans/` is gitignored.

## Facts schema reference

| source | metric_key examples |
|---|---|
| `activity` | `distance_km`, `duration_min`, `avg_hr`, `avg_speed_ms`, `calories`, `activity_type` (text), `activity_name` (text) |
| `sleep` | `duration_sec`, `deep_sec`, `light_sec`, `rem_sec`, `awake_sec`, `avg_spo2`, `sleep_score` |
| `hrv` | `last_night_avg`, `weekly_avg`, `last_night_5min_high`, `status` (text) |
| `stats` | `total_steps`, `total_distance_m`, `active_calories`, `resting_calories`, `avg_hr`, `resting_hr`, `stress_avg`, `body_battery_charged`, `body_battery_drained` |
| `body_battery` | `charged`, `drained` |
| `training_status` | `vo2max` |
| `weight` | `weight_kg`, `bmi`, `body_fat_pct` |

`source_id` holds the Garmin activity ID for `activity` facts, and `""` for daily-aggregate sources.

`push-coaching-note` also sends a Telegram message if `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` are set (optional — skipped otherwise). See `pacerai/telegram.py`.

## Automated sync (local, via launchd)

`scripts/daily_sync.sh`, scheduled via `launchd` (see `scripts/com.pacerai.dailysync.plist.example`), checks `pacerai last-synced` to avoid double-running, calls `sync-facts` for the gap, then runs a headless agent session that only writes a new coaching note if something's actually changed. Full setup is in the README.

## Caution

Local fact and note files are real health data once populated. Do not delete them without explicit user confirmation.
