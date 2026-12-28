# Portal verification

The December 2026 development checks used Python 3.12, Django 5.2 and Chromium on Linux. The admin and email update reran the database suites, portal workflow and responsive layout checks. Manual attendance load and clean launcher checks also include results from the previous build.

| Check | Observed result |
| --- | --- |
| SQLite | 34 tests passed. Three concurrency checks were skipped. |
| PostgreSQL | All 37 tests passed, including eight scans of one badge, a simultaneous QR and manual check-in, and two coordinators submitting overlapping batches. |
| Team login email | Seven automated checks cover first sign-in, expiry, reissue, failure recovery, validation, admin-created teams and offline mode. A mobile Chromium session registered a team and used a local authenticated STARTTLS test inbox to activate the team. External SMTP providers and real inbox delivery remain untested. |
| Globe and layout | Verified that the welcome and admin globes rotate without pointer movement, pause with reduced motion and resume. Checked the owner console and team accounts at four viewport widths. |
| Registration and login | Created a team, signed out, signed back in with its name and private Team ID, and reopened its project. The former role shortcut returns 404. |
| Review workflow | Uploaded a ZIP, assigned a mentor and judge, read a mentoring note as judge, downloaded the identical ZIP, submitted 25/30 and verified that team editing locked. |
| Access | Tested disabled accounts, ID replacement, unauthorised project downloads, removed assignments and closed windows. |
| Manual attendance | Two Chromium sessions at desktop and mobile widths. Checked team selection, review across two teams, a simulated network failure with no false confirmation, retry after reconnection and status refresh in the other session. |
| QR | Saved the issued PNG in Chromium, scanned the image as coordinator and confirmed duplicate handling. |
| Layout | Checked landing, login, registration, four staff dashboards, account list and event settings for page overflow at 320, 390, 1024 and 1440 px. |
| Local startup | A clean extraction installed dependencies. Both Python launch modes accepted a new owner password, created a coordinator through the browser and preserved the account on a second start. |
| Google | Tested linked identity, wrong role, replayed nonce and unverified email with a mock verifier. No live Google account or client ID was used. |

## Two coordinators checking in 1,000 people

Run `python manage.py test operations.test_roll_call.ConcurrentManualDeskTests` with a disposable development PostgreSQL database configured as described in the README. The test uses two signed-in Django test clients with CSRF checks. A barrier starts both submissions together in each of 20 rounds. Each round covers 10 teams of five, split five teams per coordinator. Each coordinator also submits one person from the other half to exercise duplicate handling.

The 40 batch requests covered 1,040 selections. The tests confirmed 1,000 distinct check-ins, 40 selections already present, 1,000 audit entries, zero duplicate rows and no missing participants. All 40 saves succeeded. These results cover correctness with two simultaneous operators. The run used local application requests and a temporary PostgreSQL server. It does not establish capacity for 1,000 simultaneous requests or measure venue latency.

The Windows batch files, physical camera, venue networks, hosted environment and peak traffic remain untested. Use the [README](../README.md) for repeatable checks. Do not put real team files or credentials in test fixtures.
