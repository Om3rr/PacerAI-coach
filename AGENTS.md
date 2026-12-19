# PacerAI Coach — agent instructions

These instructions are the same for Claude Code, Cursor, Codex, Grok Bot, and any other coding or personal agent. Read this file first. `CLAUDE.md` and the root `SKILL.md` point here.

PacerAI connects an AI assistant to Garmin training data and the coaching knowledge base in `coaching/`.

Two access paths:

1. **Remote MCP** (`https://coach.pacerai.fit/mcp`) — recommended quick start for non-technical runners. Browser Garmin sign-in, no Python install, no terminal.
2. **Local CLI** (`uv run pacerai`) — for power users and local scripts. Athlete files live under the gitignored `.coaching_plans/<user>/` directory. There is no cloud database on this path.

Prefer Remote MCP when the user wants to start coaching in chat. Use the local CLI when the user already runs `pacerai`, wants on-disk facts and notes, or is writing local scripts.

## Shared safety rules

- Never ask the user to paste passwords, MFA codes, or session tokens in chat.
- Never delete user workouts or activities unless the user explicitly asks.
- Dry-run every workout create and get confirmation before creating or scheduling.
- Easy / base runs: heart-rate targets.
- Intervals, tempo, threshold, race-pace: **pace** targets. Do not use heart rate for quality work.
- Read `coaching/SKILL.md` before coaching replies. Flag anything that needs medical referral.

## Remote MCP

**URL:** `https://coach.pacerai.fit/mcp`

**Auth:** OAuth 2.1 + Dynamic Client Registration (DCR) + PKCE. The server advertises `garmin:read` and `garmin:write` by default. The user signs in with Garmin in the browser (MFA supported). No Python install or terminal is required.

**Disconnect / wipe:** `https://coach.pacerai.fit/disconnect` or the `disconnect` MCP tool. This deletes encrypted Garmin tokens, revokes assistant access, and wipes encrypted coaching state.

### Connect

1. Add a custom MCP connector with URL `https://coach.pacerai.fit/mcp`.
2. Let the user complete Garmin sign-in in the browser. Never collect credentials in chat.
3. Confirm `garmin:read`. Request `garmin:write` when the session needs workout, activity, or course writes.
4. Pull a live snapshot (`recent_activities`, `stats`, `sleep`, `hrv`, `training_status`, `race_predictions`, `list_scheduled_workouts`) before giving advice.

### Coach from MCP

1. For a new athlete, run the `intake` prompt (or `coaching/skills/client_intake_form.md`) and persist answers with `save_athlete_profile`.
2. Read `get_athlete_profile`, `get_training_plan`, and `read_coaching_notes` before later coaching replies.
3. Use `weekly_checkin`, `build_plan`, `race_strategy`, and `injury_triage` when those sessions match the user's ask. The same material lives in `coaching/skills/`.
4. Load `pacerai://coaching/workout-rules` and `pacerai://coaching/methodology` when designing sessions or explaining the training approach.
5. After an interpretation, persist it with `add_coaching_note` or `save_weekly_checkin`.
6. Create workouts with `create_workout` (`dry_run` first) or `apply_plan` (`dry_run` plus `confirm_token`). Confirm with the user before the write.

### Running Coach MCP inventory

47 tools, 5 prompts, 2 resources.

**Core and advanced health / activity reads (`garmin:read`):** `recent_activities` (supports date ranges, offset, activity type), `activity_summary`, `activity_laps`, `activity_hr_zones`, `stats`, `sleep`, `hrv`, `heart_rate`, `body_battery`, `weight`, `training_status`, `training_readiness`, `vo2max`, `lactate_threshold`, `race_predictions`, `personal_records`, `athlete_profile`.

**Full workout and calendar lifecycle (`garmin:read` / `garmin:write`):** `list_workouts`, `get_workout`, `list_scheduled_workouts`, `get_scheduled_workout`, `list_exercises`, `create_workout` (running + strength, reps, exercises, `dry_run`), `update_workout`, `copy_workout`, `schedule_workout`, `reschedule_workout`, `unschedule_workout`, `delete_workout`, `apply_plan` (bulk create + schedule up to 12 workouts/call with pacing and `dry_run` + `confirm_token` guardrails).

**Activity writes (`garmin:write`):** `rename_activity`, `describe_activity`, `create_manual_activity`, `delete_activity`.

**Garmin courses (`garmin:read` / `garmin:write`):** `list_courses`, `get_course`, `upload_course_gpx`, `delete_course`.

**Encrypted coaching state (wiped on `disconnect`):** `get_athlete_profile`, `save_athlete_profile`, `get_training_plan`, `save_training_plan`, `add_coaching_note`, `read_coaching_notes`, `save_weekly_checkin`, `read_weekly_checkins`.

**Account:** `disconnect`.

**MCP prompts (5):** `intake`, `weekly_checkin`, `build_plan`, `race_strategy`, `injury_triage`.

**MCP resources (2):** `pacerai://coaching/workout-rules`, `pacerai://coaching/methodology`.

## Local CLI

Use this path for power users and local scripts.

### Defaults

- Always use `uv run pacerai` for Garmin data and workout operations. Do not write raw Garmin API code.
- Default user is `me`, or the sole profile in gitignored `users.json` when that file contains exactly one profile.
- Pass `--user` and `--quiet` **before** the command: `uv run pacerai --user me --quiet stats`.
- Stdout is JSON: `{"status":"ok","data":...}` or `{"status":"error","message":...}`. Diagnostics go to stderr.
- Always run `create-workout @file.json --dry-run` and get confirmation before creating or scheduling a workout.

### Deliver immediate value

Follow these steps in order.

#### 1. Install

Python 3.13+ is required. `uv` downloads a compatible interpreter automatically.

```bash
git clone https://github.com/Om3rr/PacerAI-coach && cd PacerAI-coach && uv sync
```

Or install the CLI as a tool:

```bash
uv tool install git+https://github.com/Om3rr/PacerAI-coach
```

#### 2. Verify

```bash
uv run pytest -q
uv run pacerai --help
```

Confirm the test suite passes and the CLI help lists commands.

#### 3. Log in to Garmin safely

The login form binds to `127.0.0.1` on **this** machine. A remote browser or `WebFetch` cannot complete login.

1. Start login in the background (the command blocks until the form is submitted or times out):

   ```bash
   uv run pacerai --user me login --no-browser
   ```

2. Read the `LOGIN_URL=http://127.0.0.1:<port>/login` line from **stderr**.

3. **If you have a desktop browser on the same machine:** open that `http://127.0.0.1:<port>/login` URL in the local desktop browser (not `WebFetch`, not a remote browser). Hand the screen to the user so they type their Garmin email, password, and MFA code directly into the form. After submit, the CLI saves the token to `~/.pacerai/garmin-me.token` (mode `0600`) or the macOS Keychain.

4. **If your browser cannot reach `127.0.0.1`** (sandboxed/proxy browser, or the user is on their phone):
   - Keep `uv run pacerai --user me login --no-browser` running and read `LOGIN_URL=http://127.0.0.1:<port>/login` from stderr.
   - Expose that local port temporarily with a zero-account Cloudflare Quick Tunnel:

     ```bash
     cloudflared tunnel --url http://127.0.0.1:<port>
     ```

     It prints a one-shot `https://<random>.trycloudflare.com` URL.
   - Send the user `https://<random>.trycloudflare.com/login` (or open it in the browser) so they enter their Garmin email, password, and MFA directly. Never ask them to paste credentials or tokens in chat.
   - As soon as `pacerai login` prints `Login successful`, immediately stop/kill the `cloudflared` process.

5. **If you are headless or remote with no local desktop browser:**
   - SSH port-forward: `ssh -L <port>:127.0.0.1:<port> ...` and have the user open `http://127.0.0.1:<port>/login` on their own machine, **or**
   - Cloudflare Quick Tunnel as in step 4, **or**
   - Have the user run `uv run pacerai --user me export-token` locally and store the blob in a secure environment-secret vault as `GARMIN_TOKEN_ME`. Never paste the blob in chat.

6. Verify auth:

   ```bash
   uv run pacerai --quiet stats
   ```

Optional login flags: `--timeout <seconds>`, `--no-browser`, `--port <n>`, `--force`.

#### 4. Coach from live data

Pull a current snapshot:

```bash
uv run pacerai --quiet activities --limit 10
uv run pacerai --quiet scheduled --start <today> --end <today+14d>
uv run pacerai --quiet sleep
uv run pacerai --quiet hrv
uv run pacerai --quiet training-status
uv run pacerai --quiet race-predictions
```

Then:

1. Read `coaching/SKILL.md`.
2. For a new athlete, run the intake in `coaching/skills/client_intake_form.md` and save answers to `.coaching_plans/me/profile.md`.
3. Always read `.coaching_plans/<user>/profile.md` before later coaching replies.
4. Load prior context with `read-facts` and `read-coaching-notes`. After you write an interpretation, persist it with `push-coaching-note`.

### Local facts and notes

No network database is required.

```bash
uv run pacerai --user me sync-facts --days 7
uv run pacerai --user me read-facts --start YYYY-MM-DD --end YYYY-MM-DD
uv run pacerai --user me last-synced
uv run pacerai --user me push-coaching-note --date YYYY-MM-DD --title "..." --body "..."
uv run pacerai --user me read-coaching-notes --start YYYY-MM-DD --end YYYY-MM-DD
```

Files:

```
.coaching_plans/<user>/
  profile.md
  training_plan.md
  facts/YYYY-MM-DD.json
  notes/*.md
  weekly_checkins/YYYY-MM-DD.md
```

`sync-facts` is deterministic (no AI). Interpretation is always written by the agent.

### Workout design

- Base/easy runs: heart-rate targets.
- Intervals, tempo, threshold, race-pace: **pace** targets (`pace.zone`, workoutTargetTypeId 6). Do not use heart rate for quality work.

Full CLI reference and workout JSON schema: `.claude/commands/garmin-cli.md`.

### Python

```bash
uv run python script.py
uv run pytest -q
```
