# Shasthra 2027 — System Architecture

**Version:** 0.1 (proposed design, 28 December 2026)  
**Scope:** Individual project; four staff roles; approximately 1,500 participant records. No production readiness or performance results are claimed yet.

## 1. Architecture overview

![System architecture](architecture.svg)

```mermaid
flowchart TD
  A[Admin browser] --> H[HTTPS reverse proxy]
  J[Judge browser] --> H
  M[Mentor browser] --> H
  C[Coordinator browser / QR camera] --> H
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
| Scan QR / manual check-in | Authorized admin correction | No | No | Yes |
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

## 4. QR check-in sequence

```mermaid
sequenceDiagram
    actor C as Coordinator
    participant B as Scanner browser
    participant A as Django application
    participant D as PostgreSQL
    C->>B: Scan participant badge
    B->>A: POST token + checkpoint ID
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

Manual check-in uses the same attendance constraint and requires a reason. During network or service outage, use a restricted fallback roster recording checkpoint, participant registration ID, actual check-in time and operator. Reconcile with server records after recovery; record import time separately and flag ambiguous entries for review.

## 5. Example endpoint design

| Method and path | Permission / purpose |
| --- | --- |
| POST `/login/` | Staff sign-in |
| GET `/dashboard/` | Authenticated staff, role-specific response |
| GET `/events/{id}/participants/` | Admin/coordinator; scoped search and pagination |
| POST `/events/{id}/attendance/scan/` | Coordinator; QR check-in |
| POST `/events/{id}/attendance/manual/` | Coordinator; roster-based check-in |
| GET `/events/{id}/judging/assignments/` | Judge's own assigned teams |
| POST `/evaluations/{id}/submit/` | Assigned judge; validated rubric, atomic submission |
| POST `/mentor-assignments/{id}/notes/` | Assigned mentor; save notes |
| GET `/events/{id}/reports/` | Admin, or attendance-only coordinator view |

These are proposed routes, not implemented APIs. Django's session authentication and CSRF protection apply to browser writes. Validate all request data on the server. Evaluation submission should lock or version the draft to prevent lost updates; score bounds are checked against the selected rubric before finalization.

## 6. Production failure handling

| Failure | Mitigation / recovery |
| --- | --- |
| Duplicate scans / retries | Atomic insert and unique participant/checkpoint key; return already-recorded result. |
| Venue internet outage | Never claim unconfirmed success; switch to controlled fallback roster and reconcile. |
| Camera or badge failure | Authorized registration lookup and manual check-in with reason. |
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

- The platform is a staff dashboard; participant self-service, notifications and public leaderboards are not required by the provided brief.
- QR badges scanned by coordinators are the proposed attendance method, with manual fallback. No GPS tracking or biometrics are needed.
- Event-specific roles and team assignments, scoring rubric and check-in checkpoints require organizer confirmation.
- Hosting provider, concurrent load, exact final submission date and personal-data retention policy remain unconfirmed.
- No real participant details should be included in development fixtures, screenshots or a public repository.
