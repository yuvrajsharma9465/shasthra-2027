# Production preparation — Shasthra 2027

This is a runnable application update plus a deployment reference, not a deployed service or capacity guarantee.

## Member update on Windows

For the existing Google staff release, stop the server with Ctrl+C and save `update_shasthra_members.py` beside `manage.py`. The source installer leaves private settings and the database alone. Use the existing backup helper and CA certificate in CMD.

```bat
cd /d "%USERPROFILE%\OneDrive\Documents\shasthra-2027"
set "PGSSLROOTCERT=%USERPROFILE%\Downloads\prod-ca-2021.crt"
.venv-demo\Scripts\python.exe update_shasthra_members.py --check
.venv-demo\Scripts\python.exe shasthra_backup.py
```

Continue only if preflight passes and the backup reports `BACKUP OK`. Keep the database dump private. An archive read check does not test a full restore. If preflight finds conflicting edits, keep your existing files and review the named paths.

```bat
.venv-demo\Scripts\python.exe update_shasthra_members.py
```

Type `UPDATE` to back up and replace the changed source files. Run `Start-Shasthra.cmd` and enter your Supabase database password in the hidden prompt. When asked, type `MIGRATE` to apply migration 0005 once. It adds three nullable fields for deletion dates and staff session validity. The launcher stops if it finds another pending migration plan. It does not start a mail worker.

Verify with a test account. Delete it, check that its old browser session cannot open the event, then restore and sign in again. Test member changes on a separate test team. The activity log records each change. Keep older versions offline once a member has been removed. Earlier builds ignore deletion dates and could reopen access. Use Restore in this version for accidental removals.

The two sections immediately below document older releases. Skip them if you already have Google staff sign-in.

## Staff Google update on Windows

Start from the installed team-lead release with migration 0004. The staff update has no schema or service changes. Stop the local server and save `update_shasthra_staff.py` next to `manage.py`. Run the following in CMD from the project folder.

```bat
.venv-demo\Scripts\python.exe update_shasthra_staff.py --check
.venv-demo\Scripts\python.exe update_shasthra_staff.py
```

Review the checks and type `UPDATE`. The updater saves replaced source files under the user’s Shasthra-backups folder. Run `Start-Shasthra.cmd`. See README.md for staff approval.

For a code rollback, disable unwanted Google accounts first. On converted password accounts, choose **Disconnect Google and return to password sign-in** to remove direct approval. Stop the server and run `.venv-demo\Scripts\python.exe update_shasthra_staff.py --undo`, then type `UNDO`. The updater restores the previous source only. Existing accounts, Google links, approvals and sessions remain in the database, so reversing code alone does not revoke access. Restart the original launcher.

## Earlier team-lead release on Windows

1. For an installation on release 0004, stop the old server and any separately supervised email workers. Keep private backups of source and data. Leave the existing Start-Supabase.cmd and .local-key in place.
2. In the project directory, run `.venv-demo\Scripts\python.exe update_shasthra_leader.py --check`. Run it again without `--check` and enter `UPDATE`. The installer backs up the affected source. This release requires no schema migration over 0004.
3. Launch `Start-Shasthra.cmd`. It reads the Supabase session pooler settings from Start-Supabase.cmd or the environment. Port 5432 and a locally trusted Supabase CA file at `%USERPROFILE%\Downloads\prod-ca-2021.crt` or PGSSLROOTCERT are required. Enter the database password in the hidden terminal prompt. The launcher uses verify-full and checks migration state. There is no SMTP prompt or worker.
4. Open http://127.0.0.1:8000/register/ in a signed-out window. Use a Web client ID in Event settings or GOOGLE_CLIENT_ID with the exact browser origin authorised in Google. Check that registration is open. Use an identity separate from staff. Save a test team only if you intend to write to that database.
5. In another browser profile, log in at /login/team/ with the team username and password. Confirm the same team opens and the shared login cannot manage lead access. Stop the local server with Ctrl+C. This local launcher is for development.
6. Keep previous workers disabled, including scheduled jobs. Remove obsolete SMTP credentials from your hosting environment and revoke unused keys at the provider. The legacy queue remains untouched and inactive. No automatic replay takes place.

For a fresh checkout install requirements.txt and migrate an empty, isolated database before creating the event. See README.md for the local sample launchers. The source ZIP omits private connection settings.

## Production
- Use a Linux hosting environment with a persistent secret manager and enough reserved CPU/RAM. Install requirements, configure real values using deploy/production.env.example, choose a stable secret key, and use an existing backed-up Supabase database. Never share credentials in ZIPs or GitHub.
- Supabase PostgreSQL remains authoritative. Set the transaction-pooler endpoint from the project's Connect dialog, port 6543. For one-off migration/admin commands use the session pooler on 5432 and SHASTHRA_DB_POOL_MODE=session. Prefer certificate-verifying SSL (verify-full with validated CA and hostname where supported). The example requires TLS but does not assert CA verification. Check actual available connections and billing/usage in Supabase. Never test production with synthetic event data.
- Redis must be private, authenticated if remote, and shared across all web processes; use a private loopback Redis on the same Linux machine where practical. Rate limiting and dashboard revisions use atomic counters/small cached hashes. Avoid an eviction policy that silently deletes active rate-limit keys; provision/monitor memory. Database sessions remain the authoritative fallback. Redis outages fail closed for protected operations where possible.
- Run `python manage.py migrate --noinput` after backup with the correct database; `python manage.py collectstatic --noinput`; `python manage.py check --deploy`. Deploy all web groups with identical code, env, stable secret and the same shared cache. Run regular `python manage.py clearsessions` outside event peak time.
- Example starting process split (supervise each independently with restart, memory/CPU limits and logs):
  - Read/general: `gunicorn config.wsgi --bind 127.0.0.1:8101 --workers 1 --threads 4 --timeout 30 --backlog 64 --max-requests 1500 --max-requests-jitter 100`
  - Auth: `gunicorn config.wsgi --bind 127.0.0.1:8102 --workers 1 --threads 2 --timeout 30 --backlog 32 --max-requests 1000 --max-requests-jitter 100`
  - Attendance: `gunicorn config.wsgi --bind 127.0.0.1:8103 --workers 1 --threads 4 --timeout 30 --backlog 32 --max-requests 1000 --max-requests-jitter 100`
- These are initial bounds, not an autoscaling configuration. Traffic pools reduce head-of-line blocking but still share CPU, Redis and PostgreSQL. Monitor queue saturation, 429/503 responses, DB connections, memory and p95 response time. Do not increase worker count arbitrarily.

## Cloudflare (requires host, hostname and account configuration)
1. Create the production domain/zone, Cloudflare Tunnel, and route the chosen HTTPS hostname to the local Nginx listener at http://127.0.0.1:8080. Install a supervised cloudflared connector using the official guide. Keep the tunnel credential secret.
2. Enable Always Use HTTPS at the edge. Make sure localhost listeners cannot be reached externally. Only the trusted same-host proxy overwrites X-Forwarded-Proto and X-Real-IP. Never enable trusted proxy settings on an exposed origin. For a different topology, configure HTTPS with verified origin certificates and restrict direct origin access before enabling forwarding trust.
3. Use the Nginx example with the real domain and private listeners. Run nginx -t before starting. Enable HSTS only after HTTPS and redirects are verified (start small). Don't expose Redis, Gunicorn or PostgreSQL directly.
4. Cache only fingerprinted /static/ assets. Bypass CDN cache for every other path including /live/, login, registration, all dashboard pages and downloads. Never cache authenticated HTML or JSON across users.
5. Use available Cloudflare WAF/DDoS protection. Avoid a low IP-only limit on the entire campus Wi-Fi. The app uses account, session and Google identity budgets and a generous network ceiling. Test campus NAT and mobile networks. Cloudflare plan-specific rules/quotas and host CPU/RAM remain separate.
6. Test HTTPS login, cookie flags, logout, role access, protected cache bypass, DB failover/retry and Google sign-in outage on staging before giving the public link to participants.

## Live updates and attendance
- Dashboard updates use scoped authenticated conditional polling, staff around 12 seconds, participants around 20 seconds, random jitter, short cache and exponential backoff. Hidden tabs pause. Read-only views automatically reload on real change when safe; forms show a refresh prompt rather than overwriting unsaved input. This is **near real-time**, not mandatory open WebSocket connections.
- Coordinator desk updates confirmed arrival IDs and receives the roster only when its revision changes. It keeps valid selections and removes already confirmed arrivals. Manual batch saves up to 100; simultaneous duplicates cannot create duplicate rows. Paper roster remains an outage fallback. Attendance uses manual check-in only.
- Participants retain a browser session cookie for seven days; staff eight hours. HTTPS-only production cookies, HttpOnly session identifier, SameSite=Lax, CSRF, password hashing. Passwords are never stored in localStorage or cookies. A Wi-Fi operator cannot read the HTTPS session normally; HTTPS does not protect a compromised device, stolen session or malicious certificate. A campus network is not inherently trusted.
- New projects submit an HTTPS GitHub repository link only. GitHub private repositories still require explicit GitHub collaborator permission for each authorised reviewer; portal role access does not grant GitHub access. Old private files remain restricted to authorised roles.
- Roles are enforced server-side on all protected endpoints. Participant live updates are scoped to their team; judges/mentors only assigned work. Rankings are admin-only. No new permanent credentials in logs or caches.

## Sources and capacity
- https://developers.cloudflare.com/tunnel/concepts/
- https://developers.cloudflare.com/tunnel/
- https://supabase.com/docs/guides/database/connecting-to-postgres
- https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/
- https://docs.djangoproject.com/en/5.2/topics/http/sessions/

1,500 registered users are not the same as 1,500 simultaneous requests. Measure burst login, peak live requests, overlapping check-in saves, and score/submission writes against a separate staging database and the actual production hosting plan. No free-tier capacity guarantee is implied by local tests.
