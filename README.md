# Pacerai

[![CI](https://github.com/Om3rr/PacerAI-coach/actions/workflows/ci.yml/badge.svg)](https://github.com/Om3rr/PacerAI-coach/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/badge/coverage-checked-brightgreen)](https://github.com/Om3rr/PacerAI-coach/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.13%2B-blue)](https://www.python.org/)

**AI-powered Garmin Connect coaching toolkit.** Talk to Claude Code like a personal running coach — it reads your real Garmin data and responds to natural language.

---

## What You Can Do

Just start a conversation. No commands to memorize.

**Getting started:**
> "Hi, I'm Omer. I just set up Pacerai — can you help me log in and take a look at my recent runs?"

> "I'm training for my second marathon in October. Pull my last 3 weeks of activities and tell me how my training looks."

> "I haven't been sleeping well this week. Check my sleep and HRV data and tell me if I should take it easy today."

**Weekly check-ins:**
> "It's Sunday — let's do my weekly check-in. Pull everything from Garmin and coach me through the week."

> "I felt strong this week but my easy pace HR was higher than usual. What's going on?"

**Workout planning:**
> "Design a 5×1km tempo interval session for me targeting 4:50/km and push it to my Garmin."

> "I'm running my long run tomorrow — schedule the 18km easy workout from my library for tomorrow."

**Rami (coached athlete):**
> "Pull Rami's last 5 runs — how are his easy-pace HR trends looking compared to 4 weeks ago?"

---

## How It Works

1. Claude Code reads your Garmin data through the `pacerai` CLI
2. It uses the coaching knowledge base (`coaching/`) to interpret it
3. It gives you a personalized, evidence-based response — not generic advice

**No app to install. No dashboard to visit.** Just open Claude Code in this directory and start talking.

---

## Setup (One Time)

Python 3.13 or newer. On a machine whose system Python is older, `uv` downloads a compatible interpreter for you.

### 1. Install

**uv** (Linux, macOS, and a remote agent box):

```bash
git clone https://github.com/Om3rr/PacerAI-coach.git
cd PacerAI-coach
uv sync
uv run pacerai --help
```

**poetry** still works if you already use it: `poetry install`, then `poetry run pacerai ...`. The examples below use `uv run`. Swap in `poetry run` if that is what you installed with.

### 2. Add your user

```bash
cp users.json.example users.json
# Edit users.json — add your Garmin email under your name
```

```json
{
  "omer": { "email": "you@example.com" }
}
```

`users.json` is gitignored. It only needs the email the login form should pre-fill. A name that is not in the file still works — the form asks for the email.

### 3. Log in

```bash
uv run pacerai login
```

`login` starts a small form on `127.0.0.1` and prints the URL to stderr. **Open that URL in a browser on the same machine.** The form is bound to localhost, so a browser on your laptop cannot reach a login server that is running on a remote box (and the other way around). On a remote machine, either forward the port to your local browser or use the env-var option below.

Enter your Garmin Connect credentials. **MFA is supported.** If the account uses two-factor authentication, the form asks for the one-time code from email or an authenticator app.

You only need to log in once per machine. Login uses garminconnect 0.3's mobile sign-in (the old garth session is not accepted). If a previous install saved a garth token, it is left where it is and `pacerai` asks you to run `login` again; a successful login replaces it.

Tokens are stored:

| Machine | Where |
|---|---|
| macOS (the `security` tool is available) | Keychain, service `pacerai` |
| Linux and anything else | `~/.pacerai/garmin-<user>.token` — directory mode `0700`, file mode `0600` |

**No browser on this machine:** export a token from a machine that is already logged in, and pass it in the environment. The variable name is `GARMIN_TOKEN_` plus the user name in upper case (`GARMIN_TOKEN_OMER` for the default user). It is only used when nothing is stored locally.

```bash
uv run pacerai --user omer export-token
# copy data.token_blob into GARMIN_TOKEN_OMER — never commit it
```

```bash
export GARMIN_TOKEN_OMER='<token_blob>'
uv run pacerai stats
```

---

## More Example Prompts

### First session
> "Hi, I'm [name]. Help me get set up — I want to log in and see my recent runs."

> "I just finished my first week of marathon training. Pull my activities and give me feedback."

### Daily check-in
> "Quick check — how's my body battery and sleep looking today?"

> "My resting HR was elevated this morning. Is that something to worry about?"

### Training analysis
> "Compare my easy run paces over the last 4 weeks. Am I getting more aerobic efficient?"

> "I've been running 5 days a week for a month. Am I ready to add a 6th day?"

> "My long run last weekend was 24km at 5:45/km. Is that appropriate for my current fitness?"

### Workout creation
> "Create a pyramid interval workout: 400m, 800m, 1200m, 800m, 400m at 4:40/km with 90-second recoveries. Push it to Garmin."

> "Build me an easy 60-minute run with HR cap at 148 bpm."

> "Schedule my tempo workout for Thursday."

### Coaching & planning
> "I'm 12 weeks out from my marathon. Build me a training plan."

> "I missed three runs this week — life got in the way. How do we recover?"

> "I feel like I'm plateauing. What does my data say?"

### Nutrition & recovery
> "Based on my training load this week, what should my caloric target be?"

> "I slept 5 hours last night. Should I still do my intervals?"

### Multi-user (coaches)
> "Check Rami's last week of training for a 10K. How did he do?"

> "Pull Yuval's stats and compare this week's volume to last week."

---

## Supported Users

| User | Role |
|---|---|
| omer | Default user |
| yuval | Secondary athlete |
| rami | Coached athlete |

To add a new user: add them to `users.json`, run `uv run pacerai login --user <name>`. `--user` and `--quiet` go before the command.

---

## What Claude Can Access

All data fetched live from Garmin Connect:

| Category | What's Available |
|---|---|
| Activities | Recent runs, distance, pace, HR, calories, per-lap splits |
| Sleep | Duration, deep/REM/light, SpO2, sleep score |
| HRV | Daily HRV, trends |
| Heart Rate | Resting HR, daily min/max, 7-day average |
| Body Battery | Charge/drain patterns |
| Stats | Steps, calories, stress level |
| Training Status | Garmin's load/status assessment |
| Race Predictions | Garmin's predicted times |
| Workouts | Full library — create, schedule, manage |
| Calendar | Scheduled workout history |

---

## CLI Reference (for power users)

All commands: `uv run pacerai [--quiet] [--user <name>] <command>`

Success and error results are JSON on **stdout**. The `[user] Logged in via ...` banner, and the login URL, go to **stderr**, so a caller can parse stdout without stripping a first line. `--quiet` (before the command) hides the banner.

```bash
# Activities
pacerai activities --limit 20
pacerai activities --start 2026-03-01 --end 2026-03-31 --type running
pacerai activity <id>
pacerai laps <id>          # per-lap distance, pace, HR, intensity/step

# Health metrics
pacerai sleep
pacerai hr
pacerai hrv
pacerai stats
pacerai body-battery --start 2026-04-01 --end 2026-04-04
pacerai training-status
pacerai race-predictions

# Workout library
pacerai workouts
pacerai create-workout @my_workout.json
pacerai create-workout @my_workout.json --dry-run
pacerai schedule <workout_id> 2026-04-10

# Facts & coaching sync (Supabase)
pacerai sync-facts --days 7                  # pull recent Garmin data, push as facts (no AI)
pacerai read-facts --start 2026-04-01 --end 2026-04-07
pacerai push-coaching-note --date 2026-04-07 --title "Week check-in" --body "..."
pacerai read-coaching-notes --start 2026-04-01 --end 2026-04-07

# Auth
pacerai login                 # local browser form; MFA supported
pacerai logout
pacerai export-token          # blob for GARMIN_TOKEN_<USER>
```

Stdout is JSON: `{"status":"ok","data":{...}}`.

---

## Workout Schema

Push structured workouts directly to your Garmin device:

```json
{
  "name": "Tempo Intervals",
  "sport": "running",
  "steps": [
    {
      "type": "step",
      "step_type": "warmup",
      "duration": { "type": "time", "seconds": 600 },
      "target": { "type": "heart_rate", "min": 120, "max": 148 }
    },
    {
      "type": "repeat",
      "iterations": 4,
      "steps": [
        {
          "type": "step",
          "step_type": "interval",
          "duration": { "type": "distance", "meters": 1000 },
          "target": { "type": "pace", "min_km": 4.83, "max_km": 5.0 }
        },
        {
          "type": "step",
          "step_type": "recovery",
          "duration": { "type": "time", "seconds": 90 },
          "target": { "type": "heart_rate", "min": 110, "max": 140 }
        }
      ]
    },
    {
      "type": "step",
      "step_type": "cooldown",
      "duration": { "type": "time", "seconds": 600 },
      "target": { "type": "heart_rate", "min": 115, "max": 145 }
    }
  ]
}
```

**Pace notation:** decimal minutes. `4.5` = 4:30/km. `min_km` = faster bound, `max_km` = slower bound.

---

## Facts & Coaching Sync

Persist Garmin data and coaching interpretations to Supabase so sessions have memory across time.

- **Facts** (`sync-facts` / `read-facts`) — deterministic, no AI. Flattens activities, sleep, HRV, stats, body battery, and training status into sparse rows (`user, date, source, metric_key, value`) in the `garmin_facts` table. Safe to run unattended (e.g. a future scheduled job).
- **Coaching notes** (`push-coaching-note` / `read-coaching-notes`) — AI-authored interpretations/recommendations, stored in `coaching_notes`. Claude reads facts, writes the interpretation itself, then calls `push-coaching-note` to persist it — the CLI does no AI work.

**One-time setup:** paste `supabase/schema.sql` into your Supabase project's SQL editor (this **enables RLS** so sleep/HRV/weight data is not world-readable via the anon key), then add `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` to your `.env` (see `.env.example`). If the tables already exist, run `supabase/rls_lockdown.sql` instead.

**Optional — Telegram notification on every new note:** `push-coaching-note` sends a Telegram message whenever `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set in `.env`. Create a bot via [@BotFather](https://t.me/BotFather) (`/newbot`), message it once, then visit `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your chat id. Leave unset to disable — it never blocks the note from saving either way.

### Daily sync on GitHub Actions (token secret)

Uses the existing env-var auth path (`GARMIN_TOKEN_OMER`) so the job never opens a browser or Keychain. Health data is written **only to Supabase** — it is never uploaded as a GitHub Actions artifact (this is a public repository).

1. On your Mac: `poetry run pacerai --user omer export-token`
2. Copy `token_blob` into a **repository secret** named `GARMIN_TOKEN_OMER`  
   (Settings → Secrets and variables → Actions)
3. Also set `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` (required — the job will fail closed without them)
4. Workflow: `.github/workflows/daily-export.yml` — 07:00 Israel time, plus manual **Run workflow**

This can still fail if Garmin rate-limits GitHub-hosted IPs. If that happens, keep using the local launchd sync below.

### Automated daily sync (local, via launchd)

Garmin blocks/rate-limits the OAuth login flow from GitHub Actions' shared runner IPs, so the daily sync runs locally instead, using the Keychain auth that already works on this machine. `scripts/daily_sync.sh`:

1. Checks `pacerai last-synced` — if facts are already synced for today, exits immediately (safe to fire more than once a day).
2. Otherwise runs `pacerai sync-facts` for the gap since the last sync (capped at 14 days).
3. Runs a headless Claude Code session (`claude -p`, scoped to only the `pacerai` CLI via `--allowedTools`) that reads recent facts + prior coaching notes and writes a new note **only if there's something genuinely new to say** — it won't spam a note every day just because one ran.

**Setup (one time):**

1. Edit `scripts/com.pacerai.dailysync.plist.example`, replacing `/ABSOLUTE/PATH/TO/garminus` with this repo's real path.
2. `cp scripts/com.pacerai.dailysync.plist.example ~/Library/LaunchAgents/com.pacerai.dailysync.plist`
3. `launchctl load ~/Library/LaunchAgents/com.pacerai.dailysync.plist`
4. Confirm it's registered: `launchctl list | grep pacerai`

It's scheduled for 07:00 with `RunAtLoad` as a catch-up if the Mac was off/asleep at that time — since "once a day" here means once per calendar day whenever the machine is next awake, not a fixed clock time. Logs land in `scripts/daily_sync.log` (gitignored). To stop it: `launchctl unload ~/Library/LaunchAgents/com.pacerai.dailysync.plist`.

---

## Development

```bash
uv sync
uv run pytest
uv run pytest --cov=pacerai --cov-report=term-missing
```

`poetry install --with dev` and `poetry run pytest` are the same suite. CI runs that on Python 3.13 and 3.14.

Tests cover all pure logic (pace math, workout builder, auth tokens, keychain) without requiring Garmin credentials. The CI runs on every push and PR.

---

## Project Structure

```
pacerai/
  cli.py          # CLI commands + workout schema builder
  auth.py         # Garmin client factory, token management
  keychain.py     # macOS Keychain, or ~/.pacerai token file on Linux
  login_server.py # Localhost browser login flow with MFA support
coaching/
  skills/         # 14 coaching protocols (intake, check-in, injury, race strategy...)
  research/       # Evidence base (zone 2, carb periodization, sleep, biomechanics...)
  books/          # Training book summaries (Daniels, Hansons, Pfitzinger, 80/20...)
tests/            # Pytest test suite
.github/
  workflows/
    ci.yml        # CI: test + coverage on every push/PR
```

---

## License

MIT
