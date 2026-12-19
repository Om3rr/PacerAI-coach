# PacerAI Coach

Use this skill when the user wants Garmin data, a training check-in, workout planning, or to set up PacerAI.

Follow `AGENTS.md` exactly. The short path to first value:

1. **Install:** `git clone https://github.com/Om3rr/PacerAI-coach && cd PacerAI-coach && uv sync` (Python 3.13+; `uv` fetches it) or `uv tool install git+https://github.com/Om3rr/PacerAI-coach`.
2. **Verify:** `uv run pytest -q` and `uv run pacerai --help`.
3. **Log in safely:** run `uv run pacerai --user me login --no-browser` in the background, read `LOGIN_URL=http://127.0.0.1:<port>/login` from stderr, and open that URL in a **local desktop browser on the same machine**. The user types email, password, and MFA into the form. Never ask them to paste secrets in chat. If the browser cannot reach `127.0.0.1`, run `cloudflared tunnel --url http://127.0.0.1:<port>` and send the user `https://<random>.trycloudflare.com/login`; kill `cloudflared` as soon as login succeeds. Headless: SSH port-forward, Quick Tunnel, or `GARMIN_TOKEN_ME` from a local `export-token`. Verify with `uv run pacerai --quiet stats`.
4. **Coach:** pull `activities --limit 10`, `scheduled` for the next 14 days, plus `sleep`, `hrv`, `training-status`, and `race-predictions`. Read `coaching/SKILL.md`. For a new athlete, run `coaching/skills/client_intake_form.md` and save `.coaching_plans/me/profile.md`. Dry-run every workout and get confirmation before create/schedule. Never delete user workouts.

Default `--user` is `me`. Facts and notes stay in gitignored `.coaching_plans/<user>/`. There is no cloud database.
