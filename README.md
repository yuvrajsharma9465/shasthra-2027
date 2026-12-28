# Shasthra 2027 — Hackathon Management Platform

> **Status:** Design proposal / documentation milestone. Implementation, deployment and load testing are pending.

The Shasthra 2027 management platform is a role-based web platform for managing hackathon operations, participant attendance, mentoring and project evaluation. It is designed for an event with approximately 1,500 participant records, with explicit safeguards for traffic bursts and operational failures.

## 1. Problem statement

Hackathon organizers need a central system to manage teams, check-ins, mentor interactions and judging without relying on fragmented spreadsheets or manual tracking. The platform should enforce access permissions, prevent duplicate records and recover gracefully from common failures during a live event.

## 2. Proposed features

| Role | Responsibilities |
| --- | --- |
| Admin | Manage events, staff accounts and roles; import participants and teams; view reports and audit logs. |
| Judge | View assigned teams, evaluate projects using a rubric, save drafts and submit scores. |
| Mentor | View assigned teams, record mentoring sessions and update progress notes. |
| Coordinator | Search participants, scan QR badges, record authorized manual check-ins and view attendance. |

Participants receive event-specific QR badges; a participant login is not required for the initial scope. Detailed role permissions and team assignments are enforced on the server.

## 3. Proposed technology stack

| Layer | Technology |
| --- | --- |
| Frontend | Django templates, HTML, CSS, JavaScript, Bootstrap |
| Backend | Python, Django (modular monolith) |
| Database | PostgreSQL |
| Attendance | QR badge containing an opaque random token; authenticated coordinator scanning |
| Deployment | HTTPS reverse proxy, production WSGI server, PostgreSQL with backups |
| Testing | Django tests and Locust for load tests |
| Version control | Git and GitHub |

A modular monolith minimizes deployment complexity for a short individual project. Separate application modules allow later scaling without requiring microservices for the first release.

## 4. System architecture

![Shasthra 2027 system architecture](docs/architecture.svg)

The browser sends authenticated HTTPS requests to the application. Django validates roles and event/team scope, applies business rules, and uses PostgreSQL transactions to store results. The application exposes separate attendance, evaluation, mentoring and administration modules.

See [System Architecture](docs/ARCHITECTURE.md) for the data model, QR workflow, failure-handling plan and proposed test targets.

## 5. Attendance strategy

- Each participant receives a unique, non-guessable QR badge linked to their event registration.
- Only authorized coordinators may record attendance for a selected event/checkpoint.
- The server validates the token and applies a database uniqueness constraint to prevent duplicate check-ins, including simultaneous scans.
- If a camera or QR badge fails, the coordinator can search the roster and record a manual check-in with a reason and audit entry.
- If the application/network is unavailable, staff use a controlled paper fallback roster; an authorized coordinator reconciles it when service returns. Offline automatic sync is outside the initial scope.

QR check-in confirms that a badge was presented; it does not by itself prove identity. Staff may visually verify the badge holder according to event policy.

## 6. Reliability and security

- Server-side role and object-level authorization; deny access by default.
- Password hashing, secure sessions, CSRF protection and HTTPS.
- Database constraints, atomic writes and idempotent attendance retries.
- Pagination, database indexes and bounded database connections.
- Scheduled backups, tested restoration procedure, health checks and error logs.
- No secrets or actual participant records committed to GitHub. Use synthetic records for demos and testing.
- Target capacity: 1,500 participant records. Concurrent traffic assumptions are provisional and must be verified through load tests before production use.

## 7. Implementation milestones

| Date (IST) | Deliverable |
| --- | --- |
| 28 Dec 2026 | README, system architecture and repository link |
| 29 Dec 2026 | Django project, database models, authentication and permissions |
| 30 Dec 2026 | Role-based dashboards, teams and assignments |
| 31 Dec 2026 | QR/manual attendance, evaluation and mentoring |
| 1 Jan 2027 | Integration testing, load tests, fixes and demo deployment |

Final submission is expected on 1 or 2 January 2027; exact date is pending confirmation.

## 8. Repository layout (current milestone)

```text
Shasthra_2027/
├── README.md
├── .gitignore
└── docs/
    ├── ARCHITECTURE.md
    └── architecture.svg
```

Planned source modules: `accounts`, `events`, `attendance`, `evaluations`, `mentoring`, and `reports`. No executable application is included in this design milestone, so installation and run instructions will be added when code is implemented.

## 9. Acceptance criteria (proposed)

- Each staff role can access only authorized screens and actions.
- A synthetic roster of 1,500 participants can be imported, searched and paginated.
- Repeated or concurrent scans create only one attendance entry per participant per checkpoint.
- Authorized staff can reconcile fallback attendance with a recorded reason.
- Judges can submit scores only for assigned teams; mentors can record notes only for assigned teams.
- Load and failure tests are recorded with measured results and limitations.

## 10. Open decisions

Confirm the exact submission date, attendance checkpoint rules, event/team structure, scoring rubric, expected peak concurrency, hosting environment and whether participants require their own login. Proposed features may be adjusted after organizer feedback.
