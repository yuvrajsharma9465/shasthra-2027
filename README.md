# Shasthra 2027 · Hackathon

Shasthra is a Django portal for teams and the organising committee. Teams submit their work, mentors leave reviews, judges score assigned projects and coordinators handle check-in. An owner manages the event and staff accounts.

## Hosted portal

See the [Render setup and checks](deploy/RENDER.md) for this deployment branch. The Windows launchers below are for local use.

## Assign rooms

1. Sign in as an event administrator. In **Rooms → Add room**, enter the room name and, optionally, a building or floor. Select **Create room**.
2. Choose teams, mentors and coordinators in the three tabs and select **Save room**. A team or coordinator has one room at a time. Confirm transfers before saving. To give a mentor several rooms, select that mentor in each room.
3. Search **Rooms** by team, room or staff name. The **Unassigned** tab lists teams still waiting. Use **Manage** to change assignments. Clearing a selection keeps that team or account. Only empty rooms can be deleted.
4. Each team sees its room on its dashboard. Mentors and coordinators see the teams in their own rooms under **My rooms**. Room duties do not grant private project access. Assign project reviews separately under **Teams**. At manual attendance, search by room name to narrow the roster.

## Manage members

For an existing Supabase project, follow the [member update steps](docs/PRODUCTION.md#member-update-on-windows) before starting this version. A fresh installation uses the launchers below.

Only an event admin can change membership in the portal.

- **Teams → Delete team** lets an event admin review one team and type its exact name. Confirmation expires after ten minutes. Permanent removal includes the team name, shared login, Google link, submission, all members (including previously removed members), check-ins, assignments, notes and scores. The audit log, staff accounts and external repositories remain. Back up the database before removing real records.
- **Accounts & roles → Staff** offers **Create staff account**, **Add Google staff** and a **Delete** link beside eligible staff. Review the name and role, then confirm. The member loses access to this event and their assignments close. Old sessions stay invalid after restoration. Your own account and owner console accounts are protected.
- **Teams → Open → Add member** selects the team automatically. Enter a name and optionally a registration ID. A blank ID is generated. You can also use **Participants → Add participant**. Select **Delete** from either list to remove someone from the active roster and check-in counts.
- **Shared login** applies to the whole team. Removing a name alone leaves the password valid. If the person knows it, choose **Reset the team password** on the confirmation screen. All team sessions end and the new password appears once. Share it privately with the verified lead. If the departing member is the lead, review **Team access** separately. The Google link survives a password reset made here.
- **Restore** is available under **Deleted staff** or **Deleted participants**. Staff return with their prior role and sign-in settings. Reassign their teams separately. Participants retain the original ID and attendance. Restoration keeps the current team password.

Individual staff and participant removal is reversible while the parent team still exists. Whole-team deletion is permanent. Scores, reviews, audit entries and previous check-ins stay on record. The active attendance export excludes removed participants. Existing usernames, Google identities and registration IDs remain reserved. Restore the original entry to use them again.

## Run on Windows

1. Stop any older server with **Ctrl+C**, extract the ZIP to a new writable folder and install Python 3.12 with pip if needed. Keep the old folder as a backup.
2. Choose **Start-Windows.cmd** to explore 1,500 fictional participants and 300 teams. Choose **Start-Event-Windows.cmd** to start a separate local event with no sample teams. All launchers need internet on first use to install packages.
3. The first start of each database asks you to set the owner password twice in the terminal. Characters stay hidden as you type. The username is **admin** unless the terminal asks for an unused name. No shared password is supplied.
4. Keep the terminal open. Visit [localhost:8000](http://localhost:8000/) and select **Staff login**. Enter your owner credentials.
5. In **Accounts & roles**, create staff accounts or set passwords for the sample coordinator, judge and mentor. Demo accounts with the label **Set password** cannot sign in yet. Keep the owner credentials private.

On macOS or Linux, run `python3 start_demo.py` for samples or `python3 start_demo.py --empty` for the empty local event. The launchers use **demo.sqlite3** and **event.sqlite3** respectively. Each launch reuses its database. Files are kept under **private-files**. Back up the database, private files and local secret together. Use `--port 8001` to change the port. Use `--check` to prepare dependencies and migrations without starting a server or setting a password.

The launchers bind to this computer only. For a public event, use a separate deployed instance and the checklist below.

**Keeping the previous portal's records** — Stop the server and back up the entire old folder. Extract this release separately. Before starting it, copy your existing `demo.sqlite3` or `event.sqlite3` (or both), `private-files` folder and `.local-key` into the new folder beside `manage.py`. Use the same launcher as before. Existing logins, attendance and uploaded projects stay with those files. For Supabase use the instructions in docs/PRODUCTION.md. A much older demo may ask you to create an owner and set staff passwords.

## Register and sign in

1. A new team lead chooses **Register a team** and verifies their own Google account. The form displays the verified address automatically. Use a different account from any existing staff or team login.
2. Select 1–5 people including the team lead. Enter one name per row, a team username of 3–40 characters and a unique team password of 7–12 characters. Google verification lasts up to 15 minutes. You can switch the Google account before submitting.
3. Select **Create my team**. The lead enters the team dashboard and can return using **Team login** and Google. The username is saved in lowercase. Changing the team display name leaves this new username unchanged.
4. Share only the team username and team password privately with teammates. Members choose **Team login** and enter those credentials. Everyone with the password can work on the same submission. Never reuse or share a personal Google password.
5. To change the team password, sign in with the linked Google account and use **My account** with the current team password. If lost, ask an organiser to verify the lead and reset the password under **Accounts & roles**. A reset signs out existing sessions. Replace the password when membership changes.

Teams created with the previous release can still use their exact team name and existing valid password. Staff use **Staff login**. Test separate roles in separate browser profiles.

For the existing Windows Supabase setup, run **Start-Shasthra.cmd**. See [local setup and deployment](docs/PRODUCTION.md). No email sender or delivery service is required.

**Admin** can add/edit people and teams, assign or remove reviewers, manage accounts and change registration, submission and check-in windows. The owner also has the **Owner console** for advanced records. Use **Teams → Open → Staff assignments** to assign a mentor and judge. **Remove access** keeps historical reviews. **Reopen score** puts a final score back into draft and removes it from the rankings until resubmission.

**Mentor** opens an assigned team and writes a session note. Teams submit only the GitHub repository URL and live website URL. **Judge** sees the links and mentor reviews together. Judges can save a draft or submit final marks. The first final score locks team edits. An admin can make a correction or reopen all final scores for the team. Only the team, its assigned reviewers and event admins can download a project. Review notes stay internal.

## Approve a judge, mentor or coordinator

1. As an event admin, open **Accounts & roles → Staff → Add Google staff**. Enter the staff member’s exact Gmail or Google Workspace address and select the role. Check spelling and choose **Approve access**. No password is requested and no email is sent.
2. For an existing staff member with an unlinked account, choose **Edit account**, check the email, select **Approve direct Google sign-in for this email** and save. Existing linked logins continue to work.
3. Staff open **Staff login → Sign in with Google** at `/login/staff/` in a signed-out browser. The approved Google account opens the judging desk, mentor dashboard or manual attendance screen. The staff list changes from **Approved** to **Linked** after the first sign-in.
4. Use **Edit account** to update the display name or role. A role change ends previous review assignments. Clear **Allow sign-in** to disable access. An address can be corrected before the first sign-in on a new Google-only account. Disable a linked account before replacing it with a new one.
5. Test at http://127.0.0.1:8000/login/staff/ in a private window on the server computer. Share the hosted HTTPS portal address with staff using other devices. The local address only works on the computer running Django.

Accounts created with the Google-only form have no usable password. Keep a separate password-based admin account available. Staff Google approval does not confer administrator privileges. If a role also needs access to specific teams, assign them separately.

## Sign in with Google

1. Create a Web application client for the event using the [Google Identity setup guide](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid). Register `http://localhost` and `http://localhost:8000` as authorised JavaScript origins for local tests. Add the exact HTTPS origin for deployment. Complete the consent settings and add test users if required by your Google project.
2. When the server supplies `GOOGLE_CLIENT_ID`, **Event settings** shows the public ID as **Configured** and read-only. Otherwise enter the public **Web client ID** ending in `.apps.googleusercontent.com` in that field. This flow does not need a client secret.
3. Registration links the verified Google identity to the new team immediately. Staff approved for direct access choose Google on their first visit. Other password-based staff can connect their own Google account from **My account**. Existing teams with an unlinked account can connect a matching verified Gmail or Google Workspace address with their team password. Verify the exact origin, including the port, used by the browser.
4. The server verifies the Google ID token, audience, issuer, verified email and single-use nonce. It looks up the linked Google subject. Only explicitly approved staff can bind a new Google identity on first login. A saved contact address alone grants no access. See [Google token validation](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token).

## Explore the overview

The admin view separates event tasks, administration and personal settings. Select a count or progress bar to open the relevant list. The globe rotates automatically while visible on the welcome page and admin overview. It respects the device’s reduced-motion setting.

- Press **Ctrl+K** (or **⌘K**) to search. Admins and coordinators can open a matching participant or press Enter for the full list.
- Select a count to open its roster. Switch between 4, 8 and 24 hourly buckets in IST. The last bucket includes the current hour so far. Use the chart buttons to switch views and tap a point or use the arrow keys for exact counts.
- In **Recent check-ins**, view the latest confirmed arrivals.
- Judges and mentors can combine team search with a progress card. **Remaining** includes unfinished drafts. **Session notes** puts the most documented teams first.

## Manual attendance

1. Sign in through **Staff login** with a coordinator account. **Manual attendance** opens directly. The roster works without a camera.
2. Select **Waiting** to hide finished teams. Search by team, participant name or registration ID. Each result opens the whole team. Tick the people you see. Use **Select all waiting** only if every remaining member of that team is present.
3. Move to the next team. Selections carry over until you save or clear them. **Review selection** lets you remove people before you choose **Mark N present**. A single save accepts up to 100 people and leaves unselected people unchanged.
4. Wait for confirmation. **Attendance** lists the recorded check-ins and gives you the CSV export. The manual screen refreshes attendance every 15 seconds while visible. Use the sync button for an immediate update. Reload after saving if the admin changes the roster.

**Ten teams, two coordinators** — Use separate logins on one shared event server. Agree on five teams per coordinator. Each can confirm their five teams in one save after checking names. If both mark someone, the first confirmed entry keeps its operator, method and time. Separate local installations have separate databases.

**Network problems** — Download the **Paper roster** before the event and keep it with authorised staff. It is ordered by team and shows the last confirmed status at export. An unconfirmed save keeps selections in the open tab. On reconnect, check the refreshed attendance and retry any unconfirmed selections. Closing or reloading the tab discards unsaved choices. There is no automatic offline submission. For an extended outage, write down registration ID, time and operator. Reconcile via **Participants → Check in** with the actual arrival time in IST and a note.


## Staff workspaces

| Role | Available actions |
| --- | --- |
| Admin | Add participants or import a roster, create and edit teams, maintain project links, assign staff, review final scores, export results and inspect activity. |
| Coordinator | Mark individuals or multiple teams present, reconcile paper entries and export attendance. |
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

A duplicate registration, unknown team or invalid row cancels the whole import. Registration IDs are normalized to uppercase. Keep exports, participant information, local secrets and databases out of version control.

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

The [design document](docs/ARCHITECTURE.md) includes the original data model, failure scenarios and proposed load targets. The implementation uses server-rendered Django templates, custom responsive CSS and JavaScript, with local fonts, icons. No frontend build step is needed.

| Path | Purpose |
| --- | --- |
| `config/` | Settings, routes and WSGI entry point |
| `operations/models.py`, `migrations/` | Schema and integrity constraints |
| `operations/access.py` | Server-side membership and ownership checks |
| `operations/services.py` | transactional attendance, scoring, roster import |
| `operations/portals.py`, `controls.py`, `portal_forms.py` | Registration, accounts, sign-in, protected submissions and event settings |
| `operations/views.py`, `forms.py` | Pages, validation, reports and exports |
| `templates/`, `static/` | Staff interface and locally served assets |
| `operations/test_roll_call.py` | Manual check-in, retries, two coordinators working in parallel |
| `operations/tests.py` | Role access, data isolation, workflow and race tests |

## Before a live event

Use PostgreSQL and a production WSGI server behind HTTPS. Set `SHASTHRA_DEBUG=0`, leave `SHASTHRA_DEMO` unset, provide a unique `DJANGO_SECRET_KEY` and a comma-separated `DJANGO_ALLOWED_HOSTS` list. Configure trusted proxy settings for the chosen host, collect and serve static files, run Django deployment checks, restrict account access, set up monitoring, and rehearse restore and paper reconciliation. Both launchers are for local testing. Use a shared throttle across workers, cap request size at the proxy and keep uploads outside all public media routes. Treat submissions as untrusted. Scan files before opening them and never run submitted code on the server. Set retention and cleanup rules for old uploads.

Pending work includes load testing on the chosen host, backup restoration, hosting and organiser approval of scoring rules.

Bundled assets include Inter and Manrope fonts, Lucide icons. See the corresponding license files under `static/vendor/`.

## Production and live update

See [Production preparation](docs/PRODUCTION.md) for secure sessions, role-scoped live updates, rate limits, Cloudflare Tunnel and process isolation. Manual attendance is the only new check-in method. New submissions use HTTPS links. Historical attendance and authorised old uploads are retained.

## Static event homepage

Run `python deploy/build_landing.py index.html` to build the standalone public page for the separate static host. Upload only the generated HTML to its web root. The portal and all authentication remain on Render. Rebuild after updates to the globe or portal links.
