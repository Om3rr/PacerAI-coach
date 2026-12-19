# PacerAI Coach

[![CI](https://github.com/Om3rr/PacerAI-coach/actions/workflows/ci.yml/badge.svg)](https://github.com/Om3rr/PacerAI-coach/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.13%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Local Garmin Connect CLI and coaching toolkit. An agent (or a person) reads live Garmin data through `pacerai`, interprets it with the knowledge base in `coaching/`, and stores notes on disk. No cloud database.

Agent instructions: [`AGENTS.md`](AGENTS.md) (also [`SKILL.md`](SKILL.md)). Claude Code reads [`CLAUDE.md`](CLAUDE.md), which points at the same file.

## Quick start

Python 3.13+. `uv` downloads a matching interpreter if needed.

```bash
git clone https://github.com/Om3rr/PacerAI-coach.git
cd PacerAI-coach
uv sync
uv run pytest -q
uv run pacerai --help
```

Install as a tool instead:

```bash
uv tool install git+https://github.com/Om3rr/PacerAI-coach
```

Optional profile file (gitignored). The login form pre-fills the email:

```bash
cp users.json.example users.json
# { "me": { "email": "you@example.com" } }
```

A name that is not in the file still works; the form asks for the email. Default `--user` is `me`, or the sole profile in `users.json` when one exists.

## Log in

The form binds to localhost on the machine that runs `pacerai`.

```bash
uv run pacerai --user me login --no-browser
```

Read `LOGIN_URL=http://127.0.0.1:<port>/login` from stderr and open that URL in a browser **on the same machine**. Type the Garmin email, password, and MFA code into the form. Do not paste those secrets into chat.

Useful flags: `--timeout <seconds>`, `--no-browser`, `--port <n>`, `--force`.

| Machine | Token store |
|---|---|
| macOS (`security` available) | Keychain, service `pacerai` |
| Linux and other systems | `~/.pacerai/garmin-<user>.token` (directory `0700`, file `0600`) |

**Headless / remote agent**

- Forward the port: `ssh -L <port>:127.0.0.1:<port> user@host`, then open the login URL locally, or
- If the browser cannot reach `127.0.0.1` (sandboxed browser, or the user is on a phone): keep `pacerai login --no-browser` running, start `cloudflared tunnel --url http://127.0.0.1:<port>`, and send the user `https://<random>.trycloudflare.com/login`. They type Garmin email, password, and MFA into that form. Kill `cloudflared` as soon as login succeeds. Never paste credentials or tokens in chat.
- On a machine that is already logged in: `uv run pacerai --user me export-token`, then store `data.token_blob` as `GARMIN_TOKEN_ME` in a secret vault.

Verify:

```bash
uv run pacerai --quiet stats
```

`--user` and `--quiet` go **before** the command. Stdout is JSON. The login banner and `LOGIN_URL` go to stderr.

## First coaching snapshot

```bash
uv run pacerai --quiet activities --limit 10
uv run pacerai --quiet scheduled --start 2026-04-01 --end 2026-04-15
uv run pacerai --quiet sleep
uv run pacerai --quiet hrv
uv run pacerai --quiet training-status
uv run pacerai --quiet race-predictions
```

New athlete: complete `coaching/skills/client_intake_form.md` and save `.coaching_plans/me/profile.md`. Always `create-workout @file.json --dry-run` and confirm before creating or scheduling. Do not delete workouts unless asked.

## CLI reference

```bash
uv run pacerai [--quiet] [--user <name>] <command>
```

```bash
# Activities
uv run pacerai activities --limit 20
uv run pacerai activity <id>
uv run pacerai laps <id>

# Health
uv run pacerai sleep
uv run pacerai hr
uv run pacerai hrv
uv run pacerai stats
uv run pacerai body-battery --start YYYY-MM-DD --end YYYY-MM-DD
uv run pacerai training-status
uv run pacerai race-predictions

# Workouts
uv run pacerai workouts
uv run pacerai create-workout @my_workout.json --dry-run
uv run pacerai schedule <workout_id> YYYY-MM-DD
uv run pacerai scheduled --start YYYY-MM-DD --end YYYY-MM-DD

# Local facts and notes (.coaching_plans/<user>/)
uv run pacerai sync-facts --days 7
uv run pacerai read-facts --start YYYY-MM-DD --end YYYY-MM-DD
uv run pacerai last-synced
uv run pacerai push-coaching-note --date YYYY-MM-DD --title "Week check-in" --body "..."
uv run pacerai read-coaching-notes --start YYYY-MM-DD --end YYYY-MM-DD

# Auth
uv run pacerai login --no-browser
uv run pacerai logout
uv run pacerai export-token
```

Full command list: [`.claude/commands/garmin-cli.md`](.claude/commands/garmin-cli.md).

## Local memory

Facts and coaching notes stay on disk:

```
.coaching_plans/<user>/facts/YYYY-MM-DD.json
.coaching_plans/<user>/notes/*.md
```

`.coaching_plans/` is gitignored. `sync-facts` copies Garmin metrics into those files. The agent writes interpretations with `push-coaching-note`.

Optional Telegram ping after a note: set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (see `.env.example`).

### Daily sync (launchd, optional)

`scripts/daily_sync.sh` skips work if `last-synced` is already today, otherwise runs `sync-facts` and a headless agent session that writes a note only when something changed.

1. Edit `scripts/com.pacerai.dailysync.plist.example` and replace `/ABSOLUTE/PATH/TO/PacerAI-coach` with this repo's path.
2. `cp scripts/com.pacerai.dailysync.plist.example ~/Library/LaunchAgents/com.pacerai.dailysync.plist`
3. `launchctl load ~/Library/LaunchAgents/com.pacerai.dailysync.plist`

Logs: `scripts/daily_sync.log` (gitignored). Default user: `PACERAI_USER` or `me`.

## Workout schema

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

Pace values are decimal minutes (`4.5` = 4:30/km). Easy runs use heart-rate targets; quality sessions use pace targets.

## Development

```bash
uv sync
uv run pytest -q
uv run pytest --cov=pacerai --cov-report=term-missing
uv lock --check
```

CI runs the suite on Python 3.13 and 3.14. Tests cover pace math, workout building, auth tokens, local storage, and login flags without Garmin credentials.

## Layout

```
pacerai/           CLI, auth, local store, login form
coaching/          skills, research, book notes
.coaching_plans/   gitignored athlete files
tests/
AGENTS.md          instructions for every agent
SKILL.md           short agent skill
```

## License

MIT. See [LICENSE](LICENSE).
