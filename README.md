# Garmin Family Dashboard

A self-hosted Garmin Connect dashboard for a household. Everyone gets their own
account and their own private dashboard — synced daily from Garmin Connect,
stored in SQLite, and browsable with adjustable time ranges and drill-down
charts.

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

_Light theme ("Clean & Light") and dark theme ("Dark Cockpit") — screenshots to
be added._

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
   default), then you land on your dashboard.

## Adding a second person

While `allow_registration` is `true`, anyone on your LAN can create an account
at <http://localhost:8123/setup> and link their own Garmin account. Each person
sees only their own data.

Once everyone has an account, set `allow_registration: false` in
`<data_dir>/config.yaml` and restart. The very first account can always be
created even with registration disabled, so a fresh install is never locked out.

## Configuration

Copy `config.example.yaml` to `data/config.yaml`. All values are optional.

| Key | Default | Meaning |
|---|---|---|
| `port` | `8123` | Port the server listens on |
| `sync_hour` | `7` | Local hour (0–23) for the automatic daily sync |
| `backfill_days` | `365` | Days of history pulled when an account is first linked |
| `allow_registration` | `true` | Whether new accounts can be created |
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
accept.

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
```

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

- **Each user sees only their own data.** Every row in the database is tagged
  with a `user_id` and every query is scoped to the logged-in session's user.
  There are no shared or cross-user views. The auth-scoping tests exist to keep
  it that way.
- **Garmin passwords are never stored.** They are used once during linking to
  obtain an OAuth token; only the token files are persisted, under
  `<data_dir>/tokens/<user_id>/` with `0600` permissions.
- Dashboard account passwords are stored as bcrypt hashes. Sessions are signed
  cookies naming a server-side session; signing out revokes it.

## LAN only — not hardened for the public internet

This runs over plain HTTP with no rate limiting, no HTTPS, and no brute-force
protection. It is designed for a trusted home network. Do not expose it to the
internet.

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
