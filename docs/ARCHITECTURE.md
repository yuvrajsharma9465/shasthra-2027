# Shasthra 2027 — System Architecture

**Design baseline** · 28 December 2026

The tables below preserve the original proposal. The current [portal](../README.md) adds three entry paths, separate team identities, private file downloads, credential resets, optional Google linking, registration controls and score reopening. The web app resolves staff permissions from event membership and team access from a separate account linked to exactly one team. Mentor notes are visible to the assigned judge and event admins. See the [URL configuration](../config/urls.py) for working routes.

See [verification notes](VERIFICATION.md) for the checks completed on this build.

**Scope:** Individual project; four staff roles; approximately 1,500 participant records. No production readiness or performance results are claimed yet.

## 1. Architecture overview

![System architecture](architecture.svg)

```mermaid
flowchart TD
  A[Admin browser] --> H[HTTPS reverse proxy]
  J[Judge browser] --> H
  M[Mentor browser] --> H
  C[Coordinator roster + optional QR] --> H
  H --> W[Production WSGI server]
  W --> R[Authentication and role / object authorization]
  R --> E[Event and team management]
  R --> Q[Attendance module]
  R --> S[Evaluation module]
  R --> N[Mentoring module]
  R --> P[Reporting module]
  E --> D[(PostgreSQL)]
  Q --> D
  S --> D
  N --> D
  P --> D
  D --> B[Protected backups]
  W --> L[Health checks and logs]
```

The backend is a modular Django application. Modules share a relational database, not independent network services. Start with one application deployment and a production PostgreSQL instance; scale application workers after measuring resource usage and database connections. Store sessions in a shared backend if deploying multiple application instances.

## 2. Authorization model

All actions require authenticated staff and server-side permission checks. Role membership is assigned by an administrator, not self-selected by users. Access is restricted to the relevant event and assigned teams.

| Operation | Admin | Judge | Mentor | Coordinator |
| --- | --- | --- | --- | --- |
| Manage events, staff, roster, teams | Yes | No | No | No |
| View assigned team/project | All in event | Assigned | Assigned | Roster / event only |
| Manual attendance or optional QR | No | No | No | Yes |
| Record evaluations | View/manage assignments | Own assigned evaluations | No | No |
| Record mentor notes | View/manage assignments | No | Own assigned teams | No |
| Export overall event reports | Yes | No | No | Attendance only |
| View audit logs | Yes | No | No | No |

Admin does not silently overwrite a judge's scores. Corrections use an explicit audited workflow; access to personal information is limited to operational need.

## 3. Logical data model

| Entity | Key fields and constraints |
| --- | --- |
| User | id, username/email (unique), password hash, active |
| Event | id, name, start/end time, status |
| StaffMembership | event_id, user_id, role; unique(event, user) for initial single-role-per-event policy |
| Team | id, event_id, name; unique(event, name) |
| Participant | id, event_id, team_id (nullable), registration_id, name, contact (if necessary), qr_token_digest (unique); unique(event, registration_id) |
| Checkpoint | id, event_id, name, opens_at, closes_at |
| Attendance | id, participant_id, checkpoint_id, recorded_by, recorded_at, method, reason; unique(participant, checkpoint) |
| Project | id, team_id (unique), title, description, submission_link |
| JudgeAssignment | judge_id, team_id; unique(judge, team) |
| Evaluation | assignment_id (unique), status, total, submitted_at, updated_at |
| RubricCriterion | id, event_id, name, max_score |
| CriterionScore | evaluation_id, criterion_id, score; unique(evaluation, criterion) |
| MentorAssignment | mentor_id, team_id; unique(mentor, team) |
| MentorNote | assignment_id, note, created_at |
| AuditLog | actor_id, event_id, action, object_type, object_id, timestamp, reason, metadata (redacted) |

Use foreign keys, indexes on event/team and checkpoint lookup fields, and transactions for multi-record writes. The server validates cross-event relationships (participant, team, checkpoint, staff and rubric must belong to the same event). Store timestamps in UTC and display in the event timezone.

## 4. Manual attendance and optional QR

Coordinator sign-in opens `/attendance/manual/`. The initial page loads a minimal event roster with the participant identifiers, names, team details and each person's attendance status. Searching and choosing members run locally. The visible tab refreshes confirmed IDs and the window status every 15 seconds. Save sends only the selected IDs, the checkpoint ID and the CSRF token.

Each batch contains up to 100 people. The server checks the role, checkpoint, window and roster. PostgreSQL locks participant rows in ID order. The service reads existing check-ins, creates the missing ones and writes one audit row per new arrival in a single transaction. It returns both sets of IDs. An invalid member or a failed audit write cancels the entire batch. A shared unique key on checkpoint and participant protects the first arrival across manual and QR requests.

### Optional QR check-in

```mermaid
sequenceDiagram
    actor C as Coordinator
    participant B as Scanner browser
    participant A as Django application
    participant D as PostgreSQL
    C->>B: Scan participant badge
    B->>A: POST badge token
    A->>A: Validate session, role, event and checkpoint
    A->>D: Resolve token digest and atomically insert attendance
    alt New valid check-in
        D-->>A: Insert successful
        A-->>B: 201 Recorded
    else Duplicate check-in
        D-->>A: Existing unique record
        A-->>B: 200 Already recorded
    else Invalid or unauthorized
        A-->>B: 400 / 403 / 404 as appropriate
    end
```

Generate high-entropy random badge tokens; store their digests and never include contact information in the QR. Do not log raw tokens. Reissue a badge by invalidating its previous token. Require authenticated coordinators, verify event and checkpoint windows, and use HTTPS for browser camera access. A uniqueness constraint is the final protection against race conditions. A network timeout must not be displayed as successful until the server confirms the check-in; retries return the existing record if already committed.

For live manual attendance the default note is “In-person roll call”. If a save times out, the coordinator keeps the tab open, checks confirmed attendance and retries the remaining names. For extended outages use the restricted paper roster. Record the checkpoint, registration ID, time and operator, then use individual check-in with the original time and a required note when service returns. The database tracks the recording time separately.

## 5. Example endpoint design

| Method and path | Permission / purpose |
| --- | --- |
| POST `/login/` | Staff sign-in |
| GET `/dashboard/` | Authenticated staff, role-specific response |
| GET `/events/{id}/participants/` | Admin/coordinator; scoped search and pagination |
| GET or POST `/attendance/manual/` | Coordinators load the roster, refresh status or confirm selected people |
| POST `/attendance/scan/` | Coordinators scan an optional badge |
| GET `/events/{id}/judging/assignments/` | Judge's own assigned teams |
| POST `/evaluations/{id}/submit/` | Assigned judge; validated rubric, atomic submission |
| POST `/mentor-assignments/{id}/notes/` | Assigned mentor; save notes |
| GET `/events/{id}/reports/` | Admin, or attendance-only coordinator view |

The table shows the proposed interface. See [the URL configuration](../config/urls.py) for the actual routes in this build. Django's session authentication and CSRF protection apply to browser writes. Validate all request data on the server. Evaluation submission should lock or version the draft to prevent lost updates; score bounds are checked against the selected rubric before finalization.

## 6. Production failure handling

| Failure | Mitigation / recovery |
| --- | --- |
| Duplicate scans / retries | Atomic insert and unique participant/checkpoint key; return already-recorded result. |
| Venue internet outage | Never claim unconfirmed success; switch to controlled fallback roster and reconcile. |
| Camera or badge failure | Return to Manual attendance and verify the name and registration ID. |
| Sudden arrival burst | Bounded workers/connections, indexed queries, short transactions, pagination, measured load testing. |
| Database temporarily unavailable | Clear retryable error, bounded retry for safe operations, alerts and fallback roster. |
| Application crash | Process supervisor restarts workers; health checks, logs and backups; fallback operations until recovery. |
| Accidental data loss | Protected backups and rehearsed restore; verify recovered data before reconciliation. |
| Unauthorized access | Deny by default; event/team permissions, secure sessions, CSRF protection and audit trail. |
| Score submission conflict | Transaction and version/locking checks; no silent overwrites. |

A single database can remain a point of failure. High availability, multi-region deployments and automated offline sync are not promised for the initial release. Recovery objectives depend on hosting and organizer requirements.

## 7. Capacity and verification plan

The stated requirement is approximately 1,500 participant records; concurrent users and request rates were not specified. The following are **provisional test targets**, not proven capacity guarantees:

| Test | Proposed target |
| --- | --- |
| Seed data | 1,500 synthetic participant records plus teams and staff |
| Normal traffic | 25 concurrent virtual staff users, 10 minutes |
| Peak traffic | 100 concurrent virtual staff users, 10 minutes |
| Attendance burst | 20 check-in requests/second for 60 seconds using distinct test records and retry traffic |
| Response latency | p95 under 1 second for check-in and under 2 seconds for dashboard requests, in the chosen test environment |
| Reliability | Unexpected request failure rate under 1%; zero duplicate attendance rows and no lost committed check-ins |
| Authorization | Unauthorized role and cross-event/team operations rejected |
| Recovery | Simulate network/application outage; reconcile fallback records and verify database restore |

Use Locust and Django integration tests. Record hardware/hosting configuration, workload mix, achieved throughput, p95 latency, error rate, database connections and integrity checks. If the organizer requires 1,500 simultaneous users, design and test a separate scenario before promising that capacity.

## 8. Deployment plan

Browser → HTTPS reverse proxy → WSGI application workers → PostgreSQL. Use environment variables or a hosting secret manager for credentials, disable debug mode, restrict allowed hosts, configure secure session/CSRF settings, and keep the database off the public internet. Schedule protected backups and perform a restore rehearsal. Monitor error rate, latency, disk usage and database connections; assign an event operator to respond to alerts.

## 9. Assumptions and scope boundaries

- The original brief focused on staff. The current release adds team registration and a participant submission workspace.
- Coordinators take manual attendance by team. Optional QR scans use the same register. No GPS tracking or biometrics are needed.
- Event-specific roles and team assignments, scoring rubric and check-in checkpoints require organizer confirmation.
- Hosting provider, concurrent load, exact final submission date and personal-data retention policy remain unconfirmed.
- No real participant details should be included in development fixtures, screenshots or a public repository.
