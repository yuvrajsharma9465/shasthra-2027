# Shasthra 2027 — architecture

## System design

```mermaid
flowchart TD
    U[Participant / Admin / Coordinator / Mentor / Judge] --> C[Cloudflare HTTPS and tunnel]
    C --> N[Private Nginx traffic router]
    N --> A[Authentication and registration pool]
    N --> D[Dashboard, links and reviews pool]
    N --> R[Manual attendance pool]
    A --> P[Supabase PostgreSQL pooler]
    D --> P
    R --> P
    A --> K[Shared Redis rate limits and cache]
    D --> K
    R --> K
    A --> G[Google public signing certificates]
    P --> S[Protected database backups]
```

Cloudflare and dedicated process pools are deployment configuration templates, not live infrastructure. All pools enforce the same server-side roles and share the same authoritative database. Isolation limits the impact of slow authentication and attendance work but is not separate physical infrastructure.

## Access control

| Function | Participant | Admin | Coordinator | Mentor | Judge |
|---|---|---|---|---|---|
| Own team details and project links | Own team | All teams | No | Assigned read | Assigned read |
| Manual attendance | Own status only where shown | View | Write | No | No |
| Mentor notes | No | View | No | Assigned write | Assigned read |
| Evaluation | No | View/reopen | No | No | Assigned draft/final |
| Accounts, assignments and event settings | No | Manage | No | No | No |

Django password hashing, session authentication, CSRF, role-scoped queries and HTTPS-only production session cookies. Participants retain a 7-day opaque cookie, staff 8 hours. No passwords in browser storage. Google verification is required for new team leads. The team password grants workspace access. Changing the password as a participant requires a leader session established through Google and the current team password.

### Staff sign-in

An event-specific, permissionless Django group records explicit admin approval for Google access. Membership remains the authority for the role. New Google-only users have unusable passwords. The first verified Google sign-in checks the authorised address, active membership, eligible role and absence of competing identities in a transaction. It saves the Google subject on the existing user. Later sign-ins require the same subject and address. An existing contact email by itself cannot authorise a first sign-in. Existing password and linked accounts keep their original login path unless explicitly enrolled.

The server verifies the Google ID token against the configured Web client and checks the session nonce. First sign-in requires a Google-hosted Gmail or Workspace identity with a verified email. See [Google ID verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token). Admin roles, participant accounts and cross-event accounts are excluded from the direct staff approval flow.

## Data and consistency

Event, Membership, Team, Participant, Checkpoint, Attendance, Assignment, Evaluation, MentorNote, Audit, and GoogleIdentity remain relational models. The historic MailJob table is inactive. Attendance has a unique participant/checkpoint key. Selection batches (maximum 100) use row locks in sorted order; duplicates return existing records instead of writing twice. Preserve historic check-ins. No new QR attendance, token issuance, QR asset or scanner route. Evaluation uses version checks and final lock. New project submissions store an HTTPS URL, not a file; existing private files keep authorised downloads. GitHub permissions are separate from portal permissions.

## Live updates and registration

Visible pages periodically request a small authenticated role-specific revision. Staff ~12 seconds, teams ~20 seconds. Shared short-lived revision caching, conditional 304 responses, jitter, retry backoff and paused hidden tabs limit repeated queries. Coordinator desk updates arrival IDs and sends roster data only on a changed revision. Read-only views reload on changes when safe; unsaved form content is preserved. Announcements are available to signed-in roles. No mandatory persistent WebSocket connection.

Registration verifies a signed Google ID token and a session nonce. The verified subject and email stay in short-lived server-side session state pending completion. Django validates and hashes the chosen team password. PostgreSQL commits the login, linked identity, team and participants together. Registrations for a matching name or email serialize and unique username and subject constraints prevent duplicate accounts. Public Google signing certificates can be cached per process for up to an hour within their advertised lifetime. Login tokens and passwords are never cached by this component.

Redis supports shared rate controls and cached sessions; database remains authoritative. Static assets may be cached at CDN; never cache personalised responses. User input and links are untrusted.

## Failure and recovery

| Issue | Response |
|---|---|
| Concurrent attendance | Atomic writes, deduplication, retry safely |
| Network/database unavailable | Backoff, 503, verify status before retry; paper roster |
| Google unavailable | Block new verification and retry later. Existing teams can still use their team passwords. |
| Sudden traffic | Broad shared-IP ceiling, account/session limits, bounded pools and proxy request size |
| Failed live refresh | Keep form state; show sync paused or refresh prompt |
| Data loss | Restorable private database and source backups |

See [PRODUCTION.md](PRODUCTION.md) for required deployment steps and limitations. Target: 1,500 participant records, not a guaranteed number of simultaneously active clients.
