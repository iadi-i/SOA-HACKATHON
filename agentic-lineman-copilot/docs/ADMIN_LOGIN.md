# Admin login (Bidyut Rakshak)

The whole website is restricted to pre-approved administrators. Whoever opens any address on the
site first gets the admin login; after signing in they reach the admin console and every other page
(dashboard, transformer pages with their fault-test buttons, work orders, tickets, field team).

| URL | Who |
|---|---|
| `/admin-login.html` (and the CSS, logo and script it needs), `/api/health` | anyone |
| every other page | admins only; otherwise redirected to `/admin-login.html` |
| every other file and API (`/api/*`, `/js/*`, `/photos/*`, `/docs`) | admins only; otherwise 401 |

The check is a middleware in `backend/app/main.py` (`require_login_everywhere`) that runs on the
server before any page, file or API answers. The Telegram bot, simulator and weather watch run
inside the server and are not affected. An IoT gateway posting to `/api/transformers/{id}/readings`
now also needs an admin session.

## How it works

* **No sign-up, no role API.** Admins are created only by `backend/scripts/create_admin.py`, run by
  someone who has the server secrets. There is no endpoint that creates users or changes roles.
* **Role lives on the server.** `portal_users.role` in the database decides who is an admin. Supabase
  `user_metadata` (which a user can edit) and anything the browser sends are never used.
* **Passwords:** in production, Supabase Auth checks the password (bcrypt, stored by Supabase). The
  backend calls Supabase with the service key; the browser never talks to Supabase and never sees a
  key or Supabase token. Locally (no Supabase), passwords are scrypt-hashed in `portal_users`.
* **Sessions:** random 256-bit token in an `HttpOnly`, `SameSite=Strict`, `Secure` (on HTTPS)
  cookie. Only the SHA-256 of the token is stored (`admin_sessions`). 8 h maximum, 60 min idle.
  The role is re-read from the database on every request, so removing an admin works instantly.
* **Every admin API** has `Depends(require_admin)`; admin pages check the same session before the
  file is sent. The page files live in `backend/admin_pages/`, outside the public `frontend/`.
* **Brute force:** max 5 failed logins per email and 10 per IP in 15 minutes, then HTTP 429 with
  `Retry-After` (checked before the password). Every attempt is written to `admin_audit_log`.
* **CSRF:** `SameSite=Strict` plus an Origin check on every state-changing admin request.
* **Logout** deletes the session in the database and clears the cookie. Admin pages are sent
  `Cache-Control: no-store`, and the page re-checks the session when it is restored with Back.
* **Headers** on admin pages: CSP (`script-src 'self'`, `frame-ancestors 'none'`), `X-Frame-Options: DENY`,
  `nosniff`, `Referrer-Policy: same-origin`.
* **Database:** RLS enabled on all tables with no policies, and all privileges revoked from
  Supabase's `anon` / `authenticated` roles on the admin tables. See `backend/migrations/001_admin_auth.sql`.
  The app also applies this automatically on start, so the SQL file is optional.

## Create the first admin

Run on your own computer, with the production values in `backend/.env`
(`DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`), from the `backend` folder:

```powershell
.venv\Scripts\python.exe scripts\create_admin.py you@yourdomain.org
```

It asks for a password twice (hidden, at least 12 characters), creates the user in Supabase Auth
with the email already confirmed, and marks it `admin` in `portal_users`.

Other commands:

```powershell
.venv\Scripts\python.exe scripts\create_admin.py --list
.venv\Scripts\python.exe scripts\create_admin.py you@yourdomain.org --reset-password
.venv\Scripts\python.exe scripts\create_admin.py someone@yourdomain.org --deactivate
```

`--deactivate` blocks the account and signs it out everywhere. A role change or password reset also
ends that account's sessions.

## Render

No new secret is needed: the admin login uses the `DATABASE_URL`, `SUPABASE_URL` and
`SUPABASE_SERVICE_KEY` that are already set. `render.yaml` now also sets `ADMIN_AUTH_PROVIDER=supabase`.

Optional environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `ADMIN_AUTH_PROVIDER` | `supabase` if Supabase is configured, else `local` | where passwords are checked |
| `ADMIN_SESSION_HOURS` | `8` | absolute session lifetime |
| `ADMIN_IDLE_MINUTES` | `60` | sign out after this long without activity |
| `ADMIN_ALLOWED_ORIGINS` | (empty) | extra origins allowed to send admin requests, e.g. a custom domain behind a proxy |

Steps:
1. Push to `main`. Render redeploys; the tables are created on start.
2. Create the first admin with the script above.
3. Recommended: in Supabase, **Authentication → Sign In / Providers → turn off "Allow new users to
   sign up"**. Even with sign-up on, a self-registered user is refused (403), because only
   `portal_users` grants admin access.
4. Open `https://agentic-lineman-copilot.onrender.com/admin-login.html`.

Rate-limit counters are kept in memory, which is right for one Render instance; they reset when the
service restarts.
