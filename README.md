# Shasthra 2027 · Hackathon

Shasthra is a Django portal for teams and the organising committee. Teams submit their work, mentors leave reviews, judges score assigned projects and coordinators handle check-in. An owner manages the event and staff accounts.

## Run on Windows

1. Stop any older server with **Ctrl+C**, extract the ZIP to a new writable folder and install Python 3.12 with pip if needed. Keep the old folder as a backup.
2. Choose **Start-Windows.cmd** to explore 1,500 fictional participants and 300 teams. Choose **Start-Event-Windows.cmd** to start a separate local event with no sample teams. Use **Start-Event-Email.cmd** for the same local event with registration email. All launchers need internet on first use to install packages.
3. The first start of each database asks you to set the owner password twice in the terminal. Characters stay hidden as you type. The username is **admin** unless the terminal asks for an unused name. No shared password is supplied.
4. Keep the terminal open. Visit [localhost:8000](http://localhost:8000/) and select **Organising committee**. Enter your owner credentials.
5. In **Accounts & roles**, create staff accounts or set passwords for the sample coordinator, judge and mentor. Demo accounts with the label **Set password** cannot sign in yet. Keep the owner credentials private.

On macOS or Linux, run `python3 start_demo.py` for samples or `python3 start_demo.py --empty` for the empty local event. The launchers use **demo.sqlite3** and **event.sqlite3** respectively. Each launch reuses its database. Files are kept under **private-files**. Back up the database, private files and local secret together. Use `--port 8001` to change the port. Use `--check` to prepare dependencies and migrations without starting a server or setting a password.

The launchers bind to this computer only. For a public event, use a separate deployed instance and the checklist below.

**Keeping the previous portal's records** — Stop the server and back up the entire old folder. Extract this release separately. Before starting it, copy your existing `demo.sqlite3` or `event.sqlite3` (or both), `private-files` folder and `.local-key` into the new folder beside `manage.py`. Use the same launcher as before. Existing logins, attendance and uploaded projects stay with those files. The launchers automatically apply the new team email migration after you make your backup. A much older demo may ask you to create an owner and set staff passwords.

## Send team login emails

1. On Windows run **Start-Event-Email.cmd**. On Linux or macOS run `python3 start_demo.py --empty --email`. Both use the existing `event.sqlite3`. The demo never sends mail.
2. Enter your authorised sender's SMTP host, port (587 with STARTTLS or 465 with SSL), username and SMTP app password at the terminal. Use only credentials issued for the event sender. The launcher passes these to the server for this session. It does not save them. Never paste passwords into project files, GitHub or chat.
3. Open **Event settings → Team login emails** to see if SMTP is configured. Test a registration with an address you control before opening the event. A **Sent** status means the SMTP server accepted the email. Check the actual inbox and spam folder.
4. Public registration requires the team lead's email. Only that address receives the team's username and a random password valid for 24 hours. Choose **Already a participant?**, enter the exact team name and temporary password, then choose a new private Team ID of at least 12 characters. Complete the password change within 15 minutes of starting sign-in. If that session expires, sign in again.
5. In **Teams → Add team**, entering a lead email when SMTP is enabled also sends an invitation. A roster entry, CSV import or edit alone sends no password. For existing teams go to **Accounts & roles → Participant teams → Manage access** or **Issue Team ID**. Verify the email, select **Allow sign-in** and **Email a new temporary password** and save. This immediately replaces the previous password and unlinks Google, even if delivery fails. The failed or expired filter helps find teams to retry. Verify the lead's identity before changing an address.
6. If you start without SMTP settings, new registrations receive their private ID once on screen. Previously issued temporary passwords keep their original expiry. Use the email launcher on every restart when you want email delivery.

For a hosted instance configure `SHASTHRA_SMTP_HOST`, `SHASTHRA_SMTP_PORT`, `SHASTHRA_SMTP_USER`, `SHASTHRA_SMTP_PASSWORD` and `SHASTHRA_FROM_EMAIL` in the service environment. Set `SHASTHRA_PUBLIC_URL` to your HTTPS portal origin to include the login link. With no public origin the email explains how to find the participant login. The Windows launchers are local only.

## Try the complete event flow

| Entry | What to do |
| --- | --- |
| Participate | Enter a new team name, track, lead, contact email and teammates. With email enabled, check the lead’s inbox and set a private Team ID at first sign-in. Otherwise save the ID shown once. |
| Already a participant? | Enter the exact team name as username and the private Team ID as password. Use **Submit project** to add a title, summary and a project link or PDF/ZIP up to 15 MB. |
| Organising committee | Enter your staff username and password. The server opens your assigned role. Sign out before testing another role, or use separate browser profiles. |

**Existing teams** can get credentials from **Accounts & roles → Participant teams → Issue Team ID**. Generate a new ID or enter an existing private ID with at least 12 characters. Never use a public roster number as the password. Team IDs are shared by the team. Share them privately. Passwords are hashed. Resetting an account replaces the old password and disconnects its Google login. A team name change also changes its sign-in name.

**Admin** can add/edit people and teams, issue badges, assign or remove reviewers, manage accounts and change registration, submission and check-in windows. The owner also has the **Owner console** for advanced records. Use **Teams → Open → Staff assignments** to assign a mentor and judge. **Remove access** keeps historical reviews. **Reopen score** puts a final score back into draft and removes it from the rankings until resubmission.

**Mentor** opens an assigned team and writes a session note. **Judge** sees the project, download and mentor reviews together. Judges can save a draft or submit final marks. The first final score locks team edits. An admin can make a correction or reopen all final scores for the team. Only the team, its assigned reviewers and event admins can download a project. Review notes stay internal.

## Sign in with Google

1. Create a Web application client for the event using the [Google Identity setup guide](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid). Register `http://localhost` and `http://localhost:8000` as authorised JavaScript origins for local tests. Add the exact HTTPS origin for deployment. Complete the consent settings and add test users if required by your Google project.
2. Paste the public **Web client ID** ending in `.apps.googleusercontent.com` into **Event settings**. The `GOOGLE_CLIENT_ID` environment variable overrides that field. This flow does not need a client secret.
3. Each staff member or team first signs in with local credentials. Open **My account**, enter the current password or Team ID, then connect Google. On later visits choose the matching login page and sign in directly with Google. One Google identity can be linked per account. Teams should use their designated lead’s account.
4. The server verifies the Google ID token, audience, issuer, verified email and single-use nonce. It looks up the linked Google subject. A matching email alone cannot grant access or a role. See [Google token validation](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token).

## Explore the overview

The admin view separates event tasks, administration and personal settings. Select a count, progress bar or email warning to open the relevant list. The globe rotates automatically while visible on the welcome page and admin overview. It respects the device’s reduced-motion setting.

- Press **Ctrl+K** (or **⌘K**) to search. Admins and coordinators can open a matching participant or press Enter for the full list.
- Select a count to open its roster. Switch between 4, 8 and 24 hourly buckets in IST. The last bucket includes the current hour so far. Use the chart buttons to switch views and tap a point or use the arrow keys for exact counts.
- In **Recent check-ins**, choose **All**, **Manual** or **QR** to see the latest six entries for that method.
- Judges and mentors can combine team search with a progress card. **Remaining** includes unfinished drafts. **Session notes** puts the most documented teams first.

## Manual attendance

1. Sign in through **Organising committee** with a coordinator account. **Manual attendance** opens directly. The roster works without a camera or a badge.
2. Select **Waiting** to hide finished teams. Search by team, participant name or registration ID. Each result opens the whole team. Tick the people you see. Use **Select all waiting** only if every remaining member of that team is present.
3. Move to the next team. Selections carry over until you save or clear them. **Review selection** lets you remove people before you choose **Mark N present**. A single save accepts up to 100 people and leaves unselected people unchanged.
4. Wait for confirmation. **Attendance** lists the recorded check-ins and gives you the CSV export. The manual screen refreshes attendance every 15 seconds while visible. Use the sync button for an immediate update. Reload after saving if the admin changes the roster.

**Ten teams, two coordinators** — Use separate logins on one shared event server. Agree on five teams per coordinator. Each can confirm their five teams in one save after checking names. If both mark someone, the first confirmed entry keeps its operator, method and time. Separate local installations have separate databases.

**Network problems** — Download the **Paper roster** before the event and keep it with authorised staff. It is ordered by team and shows the last confirmed status at export. An unconfirmed save keeps selections in the open tab. On reconnect, check the refreshed attendance and retry any unconfirmed selections. Closing or reloading the tab discards unsaved choices. There is no automatic offline submission. For an extended outage, write down registration ID, time and operator. Reconcile via **Participants → Check in** with the actual arrival time in IST and a note.

### Optional QR check-in

An admin can open **Participants → Badge → Issue badge** and download the QR image. Replacing a badge invalidates the previous one. A coordinator can open **Scan QR** for a single arrival and use the camera or **Select image**. A scan after manual attendance returns **Already checked in**. The reverse order is safe too.

## Staff workspaces

| Role | Available actions |
| --- | --- |
| Admin | Add participants or import a roster, create and edit teams, maintain project links, assign staff, issue QR badges, review final scores, export results and inspect activity. |
| Coordinator | Mark individuals or multiple teams present, optionally scan a badge, reconcile paper entries and export attendance. |
| Judge | Open assigned projects, save a draft, then confirm a final score. Draft versions prevent stale tabs from overwriting newer work. |
| Mentor | Record session notes for assigned teams and review prior notes on each assignment. |

The sample rubric gives 0–10 points each for innovation, execution and impact. Results average submitted totals out of 30. Drafts stay out of rankings. The MVP supports one active event per deployment and one entrance checkpoint per event. Confirm the rubric, tie policy and checkpoint requirements with organizers before using it at a live event.

### Roster import

Use a UTF-8 CSV of at most 2 MB and 5,000 rows. Create teams before importing, or leave the last column blank. The sample data includes Pixel Forge.

```csv
registration,name,team
SH-2001,Aisha Gill,Pixel Forge
SH-2002,Ravi Kapoor,
```

A duplicate registration, unknown team or invalid row cancels the whole import. Registration IDs are normalized to uppercase. Keep exports, participant information, QR screenshots, local secrets and databases out of version control.

## Development with staff accounts

Start in the project directory. The commands below use Windows PowerShell. On Linux or macOS use `python3 -m venv .venv` and `.venv/bin/python` for the remaining commands.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py setup_owner
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

These development commands use `dev.sqlite3` or the configured PostgreSQL database. The local launcher databases remain separate. The setup command creates the event, one checkpoint and the first platform owner. Users can sign in at [/login/](http://localhost:8000/login/).

### PostgreSQL

Set `PGDATABASE`, `PGUSER`, `PGPASSWORD`, `PGHOST` and `PGPORT` in the process environment before running management commands. Use a dedicated database. The demo launcher isolates itself from external database settings.

Run the automated tests from an activated virtual environment.

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

PostgreSQL tests require a development database role that can create a test database. Three concurrency tests run on PostgreSQL, including the two-coordinator exercise with 1,000 arrivals. SQLite skips them. See [Verification notes](docs/VERIFICATION.md).

## Architecture

![Shasthra 2027 system architecture](docs/architecture.svg)

The [design document](docs/ARCHITECTURE.md) includes the original data model, failure scenarios and proposed load targets. The implementation uses server-rendered Django templates, custom responsive CSS and JavaScript, with local fonts, icons and QR decoding. No frontend build step is needed.

| Path | Purpose |
| --- | --- |
| `config/` | Settings, routes and WSGI entry point |
| `operations/models.py`, `migrations/` | Schema and integrity constraints |
| `operations/access.py` | Server-side membership and ownership checks |
| `operations/services.py` | QR issuance, transactional attendance, scoring, roster import |
| `operations/portals.py`, `controls.py`, `portal_forms.py` | Registration, accounts, sign-in, protected submissions and event settings |
| `operations/views.py`, `forms.py` | Pages, validation, reports and exports |
| `templates/`, `static/` | Staff interface and locally served assets |
| `operations/test_roll_call.py` | Manual check-in, retries, QR overlap and two coordinators working in parallel |
| `operations/tests.py` | Role access, data isolation, workflow and race tests |

## Before a live event

Use PostgreSQL and a production WSGI server behind HTTPS. Set `SHASTHRA_DEBUG=0`, leave `SHASTHRA_DEMO` unset, provide a unique `DJANGO_SECRET_KEY` and a comma-separated `DJANGO_ALLOWED_HOSTS` list. Configure trusted proxy settings for the chosen host, collect and serve static files, run Django deployment checks, restrict account access, set up monitoring, and rehearse restore and paper reconciliation. Both launchers are for local testing. Use a shared throttle across workers, cap request size at the proxy and keep uploads outside all public media routes. Treat submissions as untrusted. Scan files before opening them and never run submitted code on the server. Set retention and cleanup rules for old uploads.

Pending work includes venue camera checks, load testing under expected traffic, backup restoration, hosting and organizer approval of the scoring rules. Badge possession alone cannot verify identity.

Bundled assets include Inter and Manrope fonts, Lucide icons and jsQR. See the corresponding license files under `static/vendor/`.
