# Garmin CLI Skill

You have access to a battle-tested Garmin Connect CLI (`pacerai`).
**Always use it instead of writing raw API code.** Every command outputs structured JSON.

## How to run

```bash
uv run pacerai [--quiet] [--user <name>] <command> [options]
```

Default user is **me**, or the sole profile in `users.json` when one exists. Pass `--user` only when working with another profile. `--user` and `--quiet` go before the command.

Stdout is JSON only. The `[user] Logged in via ...` banner is on stderr. `--quiet` hides it.

---

## Authentication

Tokens are stored in the **macOS Keychain** when the `security` tool exists. Otherwise they are stored in `~/.pacerai/garmin-<user>.token` (directory `0700`, file `0600`). A headless run with nothing stored locally reads `GARMIN_TOKEN_<USER>` (for the default user, `GARMIN_TOKEN_ME`) — the same blob `export-token` prints. Never commit that blob.

garminconnect 0.3 uses Garmin's mobile sign-in. A token saved by 0.2 (garth) cannot be imported; it is left in place and the command tells you to run `login` again.

`login` serves a form on `127.0.0.1` and prints `LOGIN_URL=http://127.0.0.1:<port>/login` on stderr. Open the URL in a browser **on the same machine**. Flags: `--timeout <seconds>`, `--no-browser`, `--port <n>`, `--force`. It is not reachable from another computer. The form accepts the password and, when Garmin asks, an MFA code from email or an authenticator app. Never ask the user to paste passwords, MFA codes, or tokens in chat.

```bash
# Login (local browser form, password + MFA)
uv run pacerai --user me login --no-browser
uv run pacerai --user alice login --no-browser

# Re-authenticate (force even if tokens exist)
uv run pacerai --user me login --force --no-browser

# Remove tokens
uv run pacerai --user me logout

# Print the blob for GARMIN_TOKEN_<USER>
uv run pacerai --user me export-token
```

If `get_garmin_client()` raises `RuntimeError: No valid tokens`, run the login command above or set the env var.

---

## Activities

### List recent activities
```bash
# Last 10 (default)
uv run pacerai activities

# Last 20 running activities
uv run pacerai activities --limit 20 --type running

# By date range
uv run pacerai activities --start 2026-03-01 --end 2026-03-26

# Full raw API response (when you need fields not in slim view)
uv run pacerai activities --full
```

**Slim output fields:** `id, name, type, date, distance_km, duration_min, avg_hr, avg_pace (MM:SS/km), calories`

### Get single activity
```bash
uv run pacerai activity 12345678
uv run pacerai activity 12345678 --full   # raw response
```

### Laps
```bash
uv run pacerai laps 12345678
uv run pacerai laps 12345678 --full   # raw get_activity_splits response
```

**Slim fields (one object per `lapDTOs` entry):** `lap, intensity_type, step_index, distance_m, duration_s, moving_duration_s, pace (M:SS/km), avg_hr, max_hr, avg_cadence, max_cadence, calories, elevation_gain_m, elevation_loss_m, avg_power, normalized_power`

`pace` is elapsed time over lap distance. A rest lap with no distance has `"pace": null`.

### Delete activity
```bash
uv run pacerai delete-activity 12345678
```

### Rename activity
```bash
uv run pacerai rename-activity 12345678 "Easy Run — Zone 2"
```

### Add note/description to activity
```bash
uv run pacerai describe-activity 12345678 "Felt strong. Hit all pace targets. Good progression run."
```

### Create manual activity (log a past run)
```bash
uv run pacerai create-activity \
  --start "2026-03-25T07:00:00" \
  --type running \
  --distance-km 10.5 \
  --duration-min 55 \
  --name "Morning Run"
```
`--timezone` defaults to `Asia/Jerusalem`. Common type keys: `running`, `cycling`, `strength_training`, `walking`.

---

## Workout Library

### List library
```bash
uv run pacerai workouts           # slim view (id, name, sport, updated)
uv run pacerai workouts --limit 100 --full
```

### Get single workout (full schema)
```bash
uv run pacerai workout 987654
```

### Create workout from JSON schema
```bash
# From inline JSON string
uv run pacerai create-workout '{"name":"Easy Run","sport":"running","steps":[...]}'

# From a JSON file
uv run pacerai create-workout @my_workout.json

# Dry run — print API payload without uploading
uv run pacerai create-workout @my_workout.json --dry-run
```

**Returns:** `{"status":"ok","data":{"workout_id":987654,"name":"Easy Run"}}`

### Delete workout
```bash
uv run pacerai delete-workout 987654
```

---

## Workout JSON Schema (for create-workout)

```json
{
  "name": "Threshold 3×8min",
  "sport": "running",
  "steps": [
    {
      "type": "step",
      "step_type": "warmup",
      "duration": {"type": "time", "seconds": 900},
      "target": {"type": "heart_rate", "min": 120, "max": 150}
    },
    {
      "type": "repeat",
      "iterations": 3,
      "steps": [
        {
          "type": "step",
          "step_type": "interval",
          "duration": {"type": "time", "seconds": 480},
          "target": {"type": "pace", "min_km": 4.48, "max_km": 4.65}
        },
        {
          "type": "step",
          "step_type": "recovery",
          "duration": {"type": "time", "seconds": 180},
          "target": {"type": "heart_rate", "min": 120, "max": 148}
        }
      ]
    },
    {
      "type": "step",
      "step_type": "cooldown",
      "duration": {"type": "time", "seconds": 900},
      "target": {"type": "heart_rate", "min": 120, "max": 150}
    }
  ]
}
```

### Schema reference

**`sport`:** `running` · `cycling` · `swimming` · `strength` · `walking` · `hiking`

**`step.step_type`:** `warmup` · `cooldown` · `interval` · `recovery` · `rest`

**`duration.type`:**
| type | extra field | example |
|------|-------------|---------|
| `time` | `seconds: int` | 8 min → `480` |
| `distance` | `meters: int` | 800m → `800` |
| `lap_button` | — | manual advance on watch |
| `reps` | `reps: int` | 12 reps → `12` |

**`target.type`:**
| type | fields | notes |
|------|--------|-------|
| `none` | — | no target shown |
| `heart_rate` | `min: int, max: int` | bpm |
| `pace` | `min_km: float, max_km: float` | decimal min/km. `4.5`=4:30, `5.083`=5:05, `5.833`=5:50 |

**Pace decimal quick reference:**
- 4:00/km → `4.0`
- 4:15/km → `4.25`
- 4:30/km → `4.5`
- 4:45/km → `4.75`
- 5:00/km → `5.0`
- 5:05/km → `5.083`
- 5:10/km → `5.167`
- 5:15/km → `5.25`
- 5:20/km → `5.333`
- 5:30/km → `5.5`
- 5:50/km → `5.833`
- 6:00/km → `6.0`
- 6:10/km → `6.167`

**Design rule:** Easy/base runs → `heart_rate` target. All quality work (intervals, tempo, threshold, race pace) → `pace` target. Never use HR for quality steps.

---

## Scheduling

### Schedule a library workout on a date
```bash
uv run pacerai schedule 987654 2026-03-28
```
**Returns:** `{"schedule_id": 111222, "workout_id": 987654, "date": "2026-03-28"}`

### List scheduled workouts
```bash
uv run pacerai scheduled --start 2026-03-24 --end 2026-03-30
```
**Slim fields:** `schedule_id, workout_id, name, date, sport`

Note: scheduled workouts are fetched via Garmin's calendar service (month-based). Multi-month ranges are handled automatically.

### Remove a scheduled workout
```bash
uv run pacerai unschedule 111222   # use schedule_id from 'scheduled' output
```

---

## User Metrics

### Daily stats (steps, HR, calories, stress, body battery)
```bash
uv run pacerai stats                   # today
uv run pacerai stats --date 2026-03-25
```

### Heart rate
```bash
uv run pacerai hr                      # today, slim (resting/min/max/7-day avg)
uv run pacerai hr --date 2026-03-25 --full   # full HR timeline
```

### Sleep
```bash
uv run pacerai sleep                   # last night
uv run pacerai sleep --date 2026-03-25
```
**Slim fields:** `duration_sec, deep_sec, light_sec, rem_sec, awake_sec, sleep_score, avg_spo2`

### HRV
```bash
uv run pacerai hrv
uv run pacerai hrv --date 2026-03-25
```

### Body battery
```bash
uv run pacerai body-battery
uv run pacerai body-battery --start 2026-03-20 --end 2026-03-26
```

### Weight
```bash
uv run pacerai weight --start 2026-03-01 --end 2026-03-26
```

### Training status and load
```bash
uv run pacerai training-status
```

### Race predictions
```bash
uv run pacerai race-predictions
```

### Personal records
```bash
uv run pacerai personal-records
```

---

## Common workflows

### Create and schedule a workout in one shot
```bash
# Step 1: create (note the workout_id in output)
uv run pacerai create-workout @workout.json

# Step 2: schedule it
uv run pacerai schedule <workout_id> 2026-03-28
```

### Build a full training week
Create each workout as a JSON file, upload and schedule sequentially:
```bash
for day in mon tue wed thu fri sat; do
  uv run pacerai create-workout @week/${day}.json
done
# Then schedule each with its returned workout_id
```

### Check another user's calendar
```bash
uv run pacerai --user bob scheduled --start 2026-03-24 --end 2026-03-30
```

### Local facts and coaching notes
```bash
uv run pacerai sync-facts --days 7
uv run pacerai read-facts --start 2026-03-24 --end 2026-03-30
uv run pacerai last-synced
uv run pacerai push-coaching-note --date 2026-03-30 --title "Week check-in" --body "..."
uv run pacerai read-coaching-notes --start 2026-03-24 --end 2026-03-30
```
Files live under `.coaching_plans/<user>/facts/` and `.coaching_plans/<user>/notes/`.

---

## Error output format
```json
{"status": "error", "message": "ValueError: Unknown sport 'foo'. Valid: running, cycling..."}
```
If a command fails, read the message — it tells you exactly what went wrong and what values are valid.
