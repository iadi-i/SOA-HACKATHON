# ⚡ Agentic Lineman Copilot

**Hackathon problem TX-ELE-01: IoT-Based Predictive Health Monitoring for Distribution Transformers (Odisha DISCOM)**

The sensors predict a failure. Five agents plan the fix and brief the nearest lineman in Odia or Hindi on a **real Telegram bot**. The lineman sends a repair photo back to the bot, and a **human reviewer** approves, rejects or escalates it on the website.

> Load current and oil temperature replay **real transformer data** from the public [ETT dataset](https://github.com/zhouhaoyi/ETDataset) (2 real transformers, 15-minute readings, 2016-2018, CC BY 4.0; see `backend/app/real_data.py`, turn off with `REAL_DATA=false`). Gases (H2, CH4, C2H4, C2H2) and moisture replay real hourly online-monitor readings from healthy UK power-station transformers ([Lewis et al. 2022, Zenodo](https://zenodo.org/records/5796243), CC BY 4.0). Partial discharge is simulated; faults are injected for the demo.
>
> **Live weather watch:** every 15 minutes the backend checks the next 48 h of forecast at every transformer ([Open-Meteo](https://open-meteo.com), free, no key; backup: [MET Norway](https://api.met.no), CC BY 4.0). The dashboard shows live weather for five places in Khordha district. Cyclone-force gusts (≥ 89 km/h), storms (≥ 62 km/h or thunderstorms) and heavy rain (≥ 15 mm/h or ≥ 64.5 mm/24 h) trigger a Telegram warning, in Odia / Hindi / English, to the linemen based within 30 km of the affected transformers (`backend/app/weather.py`, turn off with `WEATHER_ALERTS=false`). The dashboard's "Test cyclone alert" button runs a demo alert marked TEST. The model uses rules or synthetic data and is ready for real data. A human reviews every repair photo.

**Stack:** Python FastAPI backend · **Supabase** (Postgres database + Storage for photos) · plain **HTML, CSS and JavaScript** frontend (no build step) · Telegram Bot API (long polling).

One web service does everything: it serves the website, the REST API, the Telegram bot and the sensor simulator.

---

## Project layout

```
render.yaml                  one-click deploy to Render
backend/
  app/
    main.py                  FastAPI app: /api, /photos, and the website at /
    config.py                settings from environment variables
    database.py              Supabase Postgres (or SQLite when DATABASE_URL is empty)
    storage.py               Supabase Storage for photos (or local folder)
    seed.py                  8 transformers (Khordha / Bhubaneswar) + 3 linemen
    simulator.py             sensor drift + fault injection   <- real sensors plug in here
    risk.py                  risk score / likely fault rules  <- ML model plugs in here
    agents.py                Risk, Planner, Work-Order, Messaging, Verification agents  <- LLM hook
    vision.py                AI photo pre-check STUB          <- vision model plugs in here
    messages.py              Odia / Hindi / English templates
    telegram_bot.py          Bot API client + long-polling thread
    auth.py                  reviewer PIN + lockout after 5 wrong tries
    routes/                  transformers.py, tickets.py, system.py
  requirements.txt
  .env.example
frontend/                    plain HTML + CSS + JS (ES modules), served by FastAPI
  index.html                 Dashboard
  transformer.html           Transformer detail (charts, fault injection)
  pipeline.html              Agent pipeline, work order, phone preview
  review.html                Review queue (PIN login)
  tickets.html  linemen.html  architecture.html  about.html
  css/style.css
  js/common.js               API client, header, polling, toasts, charts
  js/<page>.js               one script per page
```

---

## Step 1: Create the Supabase project (5 minutes)

1. Sign up at https://supabase.com and click **New project**. Choose a database password and keep it safe. Pick the region closest to where you will host the backend; **Mumbai (ap-south-1)** is a good choice for Odisha.
2. When the project is ready, collect three values:
   - **DATABASE_URL**: click **Connect** (top bar), then **Session pooler**. Copy the URI and replace `[YOUR-PASSWORD]` with your database password. It looks like
     `postgresql://postgres.abcd1234:YOUR-PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres`
   - **SUPABASE_URL**: Project Settings → API → *Project URL*, e.g. `https://abcd1234.supabase.co`
   - **SUPABASE_SERVICE_KEY**: Project Settings → API → *service_role* key (marked secret).

You don't need to create any tables or buckets. On first start the backend creates the 5 tables, seeds the demo data, and creates a public Storage bucket called `repair-photos`. It also turns on Row Level Security for every table. That blocks Supabase's public REST API, so only this backend can read or write the data.

> ⚠ The `service_role` key and the database password are full-access secrets. They belong only in the backend's environment variables. They never go in the frontend or in git.

## Step 2: Create the Telegram bot (2 minutes)

1. In Telegram, open **@BotFather** and send `/newbot`.
2. Pick a display name (e.g. *Lineman Copilot*) and a username ending in `bot`.
3. Copy the token BotFather gives you (`123456789:AA...`).

> Only **one** running copy of the app can use a bot token at a time. If you deploy it live, stop any local copy, or give the local copy a second test bot.

## Step 3: Make it live on Render (10 minutes)

1. Push this folder to a GitHub repository. `.gitignore` already keeps `.env`, the database and photos out of it.
2. On https://render.com choose **New → Blueprint**, pick the repo, and Render reads `render.yaml`.
3. Set the required secret values when asked. Render sets `APP_ENV=production` from the Blueprint; the app refuses to start if a required value is missing or the reviewer PIN is shorter than 8 characters.

   | Key | Value |
   |---|---|
   | `DATABASE_URL` | Supabase session pooler URI (Step 1) |
   | `SUPABASE_URL` | Supabase project URL |
   | `SUPABASE_SERVICE_KEY` | Supabase service_role key |
   | `TELEGRAM_BOT_TOKEN` | from BotFather |
   | `REVIEWER_PIN` | a PIN of **8+ characters**; the site is public |

4. Click **Apply**. After the build you get a URL like `https://agentic-lineman-copilot.onrender.com`. That is your live site.
5. Check that the status bar at the top shows `DB: Supabase Postgres · Photos: Supabase Storage` and `Telegram @yourbot polling`.

The Blueprint sets `SUPABASE_BUCKET=repair-photos`. Use the Supabase **Session pooler** connection string for `DATABASE_URL`; keep all keys and passwords in Render's environment settings, never in the repository. The local `backend/.env.example` contains placeholders only.

**About Render's free plan:** it sleeps after 15 minutes without web visits, and while it sleeps the Telegram bot doesn't answer. Messages wait in Telegram and are handled as soon as someone opens the site. Before a demo, open the site once (the first load takes about 30–50 seconds). To keep it awake all the time, change `plan: free` to `plan: starter` in `render.yaml`.

**Other hosts** (Railway, Fly.io, a VM) work too. Install with `pip install -r backend/requirements.txt`, then start with:
`uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $PORT`
Run **one** instance only, because the bot and simulator run inside the web process.

## Run locally (Windows / PowerShell)

Use one FastAPI server for both the frontend and backend. It serves the HTML/CSS/JS pages and `/api` from the same origin, so you do not need VS Code Live Server or a second terminal.

From the repository root, create the Python environment and install dependencies once:

```powershell
if (-not (Test-Path .\backend\.venv\Scripts\python.exe)) { py -m venv backend\.venv }
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Start the app from the repository root:

```powershell
npm.cmd run dev
```

The launcher runs one reload-enabled FastAPI server for both the frontend and API. It defaults to local SQLite and disables Supabase, overriding matching values in `.env`. Telegram is disabled unless you explicitly provide a local test token. Open http://127.0.0.1:8000; API docs are at `/docs`. Local data is stored in `backend/lineman.db` and `backend/photos/`. Stop with **Ctrl+C**. From Command Prompt, use `npm run dev`.

To enable Telegram locally, create a separate test bot and set its token only in the current PowerShell session before starting:

```powershell
$env:LOCAL_TELEGRAM_BOT_TOKEN = "PASTE_TEST_BOT_TOKEN_HERE"
npm.cmd run dev
```

Only one running app can poll a bot token at a time; do not use the same token locally and on Render simultaneously.

## Link a lineman (he presses Start)

| ID | Name | Language | Base |
|----|------|----------|------|
| 1 | Ramesh Behera | Odia | Khordha |
| 2 | Sanjay Kumar | Hindi | Jatni |
| 3 | Pradeep Mohanty | Odia | Pipili |

On the phone, open the bot (the Linemen page links to it) and press **Start**. If the Telegram first name is Ramesh, Sanjay or Pradeep, he is linked automatically. Otherwise send `/start <ID>`, e.g. `/start 1`. The Linemen page shows *Linked to Telegram* within 3 seconds, and any waiting work order is sent right away.

---

## Demo script

This takes under a minute. Before you start, link your phone as **lineman 1 (Ramesh, Odia)** with `/start 1`.

1. **Dashboard.** Eight transformers are live. TX-215 Jatni already sits on *Watch*.
2. Click **TX-482 Khordha**, then **⚡ Moisture in oil**. H₂ and moisture climb, and within about 10–15 seconds risk passes 70 % and the status turns *Critical*.
3. Open **Agent pipeline**. The five agents light up in turn and the work order appears (silica gel breather and oil sample kit).
4. **The phone buzzes** with the Odia instruction (English below it). On the site, toggle Odia / Hindi / English and press ▶ *Voice note*.
5. On the phone, **send any photo** to the bot. It replies *"Photo received. Waiting for review."*
6. The site shows **"New photo received"**. Open **Review queue** and enter the PIN. You see the photo, fault, tools and AI suggestion.
7. Click **✓ Approve**. The phone gets *"Ticket … closed, thank you"*, the ticket turns **Closed**, and TX-482 goes back to green.

You can also show:
- **Reject** with a note. The lineman gets "please retake" plus your note, and the ticket moves to **retake** until he sends a new photo.
- **Escalate.** The lineman is told an engineer will review it.
- **No Telegram?** In *Review queue → Waiting for lineman's photo*, click **📤 Simulate photo** and upload a JPG or PNG.

---

## REST API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/transformers`, `/api/transformers/{id}` | risk, reasons, 30-day failure probability |
| GET | `/api/transformers/{id}/history` | last ~3 min of readings for charts |
| POST | `/api/transformers/{id}/inject-fault` | `{"fault": "overload" \| "moisture" \| "partial_discharge" \| "arcing"}` |
| POST | `/api/transformers/{id}/reset` | back to healthy |
| POST | `/api/transformers/{id}/readings` | **real sensor ingestion** |
| GET | `/api/tickets?status=pending_review` | comma-separated statuses allowed |
| GET | `/api/tickets/{id}` | with history |
| POST | `/api/tickets/{id}/review` 🔒 | `{"decision": "approve" \| "reject" \| "escalate", "note": ""}` |
| POST | `/api/tickets/{id}/simulate-photo` 🔒 | multipart `file`, acts as if the lineman sent it |
| POST | `/api/tickets/{id}/resend` 🔒 | retry Telegram delivery |
| GET | `/api/linemen`, `/api/agent-log`, `/api/queue`, `/api/stats` | |
| POST | `/api/auth/verify` | `{"pin": "..."}` |

🔒 = needs header `X-Reviewer-PIN`. After 5 wrong PINs, an IP is locked out for 5 minutes.

Ticket lifecycle: `assigned` (lineman not on Telegram yet) → `awaiting_photo` → `pending_review` → `closed`, `retake` (back to waiting for a photo) or `escalated`.

## Where teammates plug things in

| To add | Edit | Keep this contract |
|---|---|---|
| Real sensors | POST to `/api/transformers/{id}/readings` | fields in `ReadingIn` |
| Trained ML model | `backend/app/risk.py → evaluate()` | return `risk_score, likely_fault, status, reasons, failure_prob_30d` |
| LLM agents | `backend/app/agents.py → _llm_hook()`, `messages.build_work_message()` | same dict in, dict out |
| Vision model | `backend/app/vision.py → precheck()` | return `label, confidence, model, notes` |

## Admin login

The whole site requires an admin login: any address redirects to `/admin-login.html` until a
pre-approved administrator signs in. They then get the admin console at
`/admin/dashboard` (fleet risk, 30-day failure probability, fault detection, weather, sensors,
activity and a security audit log). There is no sign-up: create admins with
`backend/scripts/create_admin.py`. Details, environment variables and the security model are in
[docs/ADMIN_LOGIN.md](docs/ADMIN_LOGIN.md).

## Security notes

- Secrets (bot token, Supabase service key, database password, PIN) live only in backend environment variables. The browser never sees them.
- RLS is enabled on every table, so Supabase's public REST API can't read or change the data.
- Photos are limited to 10 MB and must be real JPEG, PNG or WEBP files. They are stored under random, unguessable names in a public bucket so the browser can display them.
- Telegram chat IDs never leave the server. Telegram errors are logged without the token and never crash the server.
- Fault injection and reset are deliberately left open so judges can try the demo. Everything that changes tickets needs the reviewer PIN.
