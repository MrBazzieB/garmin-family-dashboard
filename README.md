# Garmin Family Dashboard

A self-hosted Garmin Connect dashboard for a household. Everyone gets their own
account and their own private dashboard — synced from Garmin Connect, stored in
SQLite, and browsable with adjustable time ranges and drill-down charts. What
you share with the rest of the family is up to you, and starts at nothing.

- **Today**: last night's HRV, resting heart rate, sleep and breathing against
  *your own* usual range, one plain-language verdict, and what changed. No AI
  involved.
- **Family**: see each other's steps and workouts, cheer, and run challenges
  ("most steps this week", "500 km together"). Opt-in per person and per
  category. Has a wall-display mode for a tablet in the kitchen.
- **Activities**: your whole history with search, sport filters and totals. Each
  activity has its route, heart rate, pace and elevation charts, and how it
  compares with similar efforts.
- **Insights**: fitness, fatigue and form; personal bests and streaks; which of
  your measurements move together; and a year in review.
- **Journal**: tag your days (alcohol, late meal, sick, or your own tags) and see
  what each tag does to the next morning's readings.
- **40 metrics**: steps, sleep, resting heart rate, Body Battery, VO2 max,
  HRV, training readiness, endurance score, race predictions, weight, and
  more — browsable in a data explorer with per-metric previews.
- **Per-activity detail** (`/activity/:id`): splits with pace, HR/power
  zones, weather, gear, exercise sets.
- **Minute-level day view** (`/day/:date`): heart rate, stress, Body Battery,
  SpO2, and respiration through the day, with activity-span shading.
- **Personal goals** ("10,000 steps a day", "keep resting HR under 52") with
  progress bars — goals live in this app and are never written to Garmin.
- **Customizable dashboards**: add/remove cards on the main dashboard, and
  build any number of saved dashboards from the metric catalog.
- **Upcoming races** synced from your Garmin race calendar, with countdowns.
- **Optional AI Coach** (bring your own key — or a local model): chat with
  your data by typing or talking, "Explain this chart", build charts from a
  prompt, propose goals, and negotiate multi-week training plans with weekly
  target tracking.
  It builds an **athlete profile** from your last six months of data — a briefing
  you can read and edit — and remembers what you tell it in chat.

FastAPI + SQLite backend, React SPA frontend, one Docker container.

## Screenshots

All from the built-in demo family.

| | |
|---|---|
| ![Dashboard](screenshots/dashboard.png) | ![Family page](screenshots/family.png) |
| ![Insights, dark theme](screenshots/insights-dark.png) | ![An activity, dark theme](screenshots/activity-dark.png) |

## Try it without a Garmin account

```bash
docker build -t garmin-dashboard .
docker run --rm -p 8124:8124 garmin-dashboard garmin-dashboard demo --host 0.0.0.0
```

Open <http://localhost:8124> and sign in as `alex`, `sam` or `maya` with the
password `demo-family`. The family is made up; the data goes through the same
sync as the real thing. From a checkout, `uv run garmin-dashboard demo` does the
same and keeps its data in `demo-data/`.

## Quick start (Docker)

```bash
git clone https://github.com/MrBazzieB/garmin-family-dashboard.git
cd garmin-family-dashboard
docker compose up -d --build
```

Open <http://localhost:8123> and follow the setup wizard:

1. **Create your dashboard account** — this is a local account, unrelated to Garmin.
2. **Connect your Garmin account** — enter your Garmin Connect email and password.
   They are used once to obtain an access token and are never stored.
3. **Enter your verification code** if Garmin asks for one (MFA).
4. The first sync runs in the background and pulls your history (365 days by
   default). It takes a while; the dashboard shows how far it is and fills in as
   it goes, newest days first.

## Adding people

New accounts need an invite link. There are two kinds, and each works once, for
a week:

- **Into your family**: open **Family** and choose **Invite to your family**.
  Joining shows the others your name. Steps, workouts, sleep and recovery are
  each shared only if you switch them on, with everyone in the family, and
  disappear from their screens when you switch them off. Joining a challenge
  shares your total for that challenge's dates. You can be in one family at a
  time.
- **Onto the server only**: open **Settings** and choose **Make an invite
  link**, for a friend who wants a dashboard of their own. They get a private
  account, neither of you sees the other's data, and they can start a family of
  their own.

The very first account needs no invite. To let anyone who can reach the
dashboard create an account at `/setup`, set `allow_registration: true` in
`<data_dir>/config.yaml` and restart; `false` allows no new accounts at all.

## Configuration

Copy `config.example.yaml` to `data/config.yaml`. All values are optional.

| Key | Default | Meaning |
|---|---|---|
| `port` | `8123` | Port the server listens on |
| `sync_hour` | `7` | Local hour (0–23) for the automatic daily sync |
| `backfill_days` | `365` | Days of history pulled when an account is first linked |
| `refresh_after_minutes` | `120` | Opening the dashboard, or a family board you are on, syncs your last two days when your last sync is older than this. `0` leaves it to the daily sync and "Sync now" |
| `allow_registration` | `invite` | Who can create an account: `invite` for people with an invite link, `true` for anyone who can reach the dashboard, `false` for nobody |
| `secure_cookies` | `false` | Mark the session cookie `Secure` so browsers only send it over HTTPS. Set `true` when the dashboard is served over HTTPS (e.g. behind a TLS-terminating proxy or CDN); leave `false` on plain-HTTP LAN installs, where a `Secure` cookie would never be sent back |
| `intraday_retention_days` | `7` | Days of minute-level intraday detail (heart rate, stress, Body Battery, SpO2, respiration) kept; older days are pruned after each sync — daily aggregates are unaffected |

`GARMIN_DATA_DIR` (default `./data`, `/data` in the container) sets the data
directory. It holds `garmin.db`, `tokens/`, `config.yaml`, and `session_secret`
— back up that one directory and you have backed up everything.

## AI Coach configuration

The AI Coach is optional; the dashboard is fully functional without it. Each user
configures their own provider under **Settings** in the web UI; no configuration
file entries are required.

The coach integrates with three types of AI endpoints:

| Provider | Endpoint | Authentication |
|---|---|---|
| **Anthropic** | `https://api.anthropic.com` | Anthropic API key; model e.g. `claude-opus-5` |
| **OpenAI-compatible** | `https://api.openai.com/v1` (or any compatible endpoint—OpenRouter, etc.) | Provider's API key; model name from that provider |
| **Local** | `http://localhost:8081/v1` (llama.cpp) or `http://localhost:11434/v1` (Ollama); from Docker use `http://host.docker.internal:8081/v1` or `http://host.docker.internal:11434/v1` | No key needed |

Each user enters their provider, endpoint, API key (if applicable), and model name
in Settings. Click **Test connection** to verify the endpoint before saving.

For instance-wide seed defaults, add these optional keys to `config.yaml`:
- `llm_provider` — provider type (`anthropic`, `openai_compatible`, or `local`)
- `llm_api_url` — endpoint URL
- `llm_model` — model name or identifier
- `llm_api_key` — API key (if applicable)
- `llm_thinking` — `disabled` turns off DeepSeek-style model thinking for the
  instance LLM (OpenAI-compatible and local endpoints only). Reasoning models
  count thinking against the output budget, which can cut a profile short.
  Users with their own settings set this per user in Settings instead.
- `coach_settings_locked` — `true` gives every user the instance LLM above;
  per-user coach settings are ignored and the Settings form is read-only
  (default `false`)

Unless `coach_settings_locked` is set, a user's saved settings override the
instance defaults. A user who saves settings without a key against the
instance's own `llm_api_url` keeps using the instance key; that key is never
sent to any other endpoint.

Chart data and chat messages are sent to whichever provider you configure. API
keys are stored in `garmin.db` on your machine. The coach can read your synced
data; its only writes are goal and training-plan proposals you must explicitly
accept, and memories you can delete. It sees your journal's tags but not its
notes, and never anyone else's data, shared or not.

You can talk to the coach instead of typing. Tap the mic button next to Send,
speak, and your words appear in the message box as you talk. Tap Send when you
are done. Every coach reply has a Read aloud button, and a reply to a message
you dictated is read aloud without a tap. A reply to a typed message stays
quiet.

The mic button needs a browser with speech recognition (Chrome, Edge, Safari,
or Firefox on desktop) and a page served over HTTPS or from localhost, so a
plain-HTTP LAN install shows no mic. Many Linux Chromium builds have the mic
button but no speech service behind it, so dictation fails there. The browser's
own speech service turns speech into text, and in Chrome, Edge, and Safari that
service can send the audio to Google, Microsoft, or Apple. The dashboard server
never receives the audio. Read aloud uses the voices installed on your device.

## Local development

Backend:

```bash
uv venv && uv pip install -e ".[dev]"
uv run garmin-dashboard serve      # http://localhost:8123
uv run garmin-dashboard sync       # sync all linked users once and exit
uv run garmin-dashboard demo       # a made-up family, on port 8124
```

`garmin-dashboard reset-password <username>` gives someone who forgot theirs a
new random one and signs them out everywhere.

Frontend (Vite dev server, proxies `/api` to port 8123):

```bash
cd frontend && npm install && npm run dev
```

## Tests

```bash
uv run pytest              # backend
cd frontend && npm test    # frontend
```

## Privacy

- **Each user sees only their own data, plus what family members chose to
  share.** Every row in the database is tagged with a `user_id` and every query
  is scoped to the logged-in session's user. `family.py` is the one module that
  reads another user's rows, and only for members of the same family, in the
  categories they switched on. Weight, body composition, journal, goals, coach
  chats, routes and heart-rate detail can't be shared at all. The auth-scoping
  tests exist to keep it that way.
- **Routes are drawn without a map service**, because loading map tiles would
  tell someone where you live.
- **Your data is yours.** Under Settings you can download everything as CSV files
  or delete your account and all its data.
- **Garmin passwords are never stored.** They are used once during linking to
  obtain an OAuth token; only the token files are persisted, under
  `<data_dir>/tokens/<user_id>/` with `0600` permissions.
- Dashboard account passwords are stored as bcrypt hashes. Sessions are signed
  cookies naming a server-side session; signing out revokes it.

## LAN only — not hardened for the public internet

This runs over plain HTTP with no HTTPS of its own. Ten wrong passwords lock a
username out for 15 minutes, but nothing else is rate limited. It is designed
for a trusted home network. Do not expose it to the internet. If you put it
behind an HTTPS proxy anyway, set `secure_cookies: true` and leave
`allow_registration` at `invite`.

## Deployment notes

`docker compose up -d --build` from the checkout works fine for a home server.
For a longer-lived deployment, consider pinning the image to a specific build
(`docker build -t garmin-dashboard:<tag> .`), setting `TZ` in the container
environment so the daily sync runs at the intended local hour and activities
land on the right calendar day, and backing up the data directory (use
`sqlite3 garmin.db ".backup ..."` for a consistent copy while the app is
running — the DB is in WAL mode, so a plain file copy can catch it mid-write).

## License

MIT — see [LICENSE](LICENSE).
