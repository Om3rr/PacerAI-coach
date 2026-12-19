# PacerAI — Context for hosted chat projects

PacerAI is a Garmin Connect coaching toolkit. The `pacerai` CLI may not be available inside a hosted Project chat. When it is available, facts and coaching notes live in local files under `.coaching_plans/<user>/`.

## Facts — raw Garmin data, sparse format

One row per `(user, date, source, metric_key)`. `source` is one of: `activity`, `sleep`, `hrv`, `stats`, `body_battery`, `training_status`, `weight`. `metric_value` holds numbers, `metric_text` holds strings (only one is populated per row). New metric types can appear at any time — don't assume a fixed set of `metric_key`s.

Common keys: `distance_km`, `duration_min`, `avg_hr`, `calories` (activity) · `duration_sec`, `sleep_score`, `avg_spo2` (sleep) · `last_night_avg`, `status` (hrv) · `total_steps`, `resting_hr`, `stress_avg` (stats) · `charged`, `drained` (body_battery) · `vo2max` (training_status).

This data is purely mechanical — nobody has interpreted it yet.

Read it with `uv run pacerai read-facts --start YYYY-MM-DD --end YYYY-MM-DD`.

## Coaching notes — dated interpretations

One note file per interpretation: `note_date`, optional `period_start`/`period_end`, `title`, `body`, `tags`, `generated_by`, `status`.

This is where prior coaching judgment lives — read it before giving new advice so you don't repeat or contradict a prior recommendation.

Read notes with `uv run pacerai read-coaching-notes --start YYYY-MM-DD --end YYYY-MM-DD`. Persist a new note with `uv run pacerai push-coaching-note`.

## How to use this as a coach

1. Read recent facts and notes for the athlete and date range in question.
2. Reason over the facts yourself — PacerAI never auto-generates interpretations.
3. If you produce a new recommendation worth remembering, write it back with `push-coaching-note` from the PacerAI repo.
4. Follow `AGENTS.md` for install, login, and safety rules. Never ask the user to paste passwords, MFA codes, or tokens in chat.
