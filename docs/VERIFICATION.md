# Member management

All checks used synthetic accounts in isolated local databases. The tests made no changes to a live project.

- PostgreSQL passed all 73 tests. SQLite passed 66 with 7 database-specific skips. Django checks and the migration consistency check passed.
- A PostgreSQL upgrade from 0004 preserved a sample owner, participant and check-in. Cancelling left the schema unchanged. A second start after migration skipped confirmation.
- Tests exercised staff and participant deletion and restoration, Google sign-in with simulated responses, old sessions after restoration, shared password rotation, protected owner accounts, cross-event isolation and two admins trying to delete one another concurrently.
- Chromium exercised staff removal and restore, adding a team member, resetting the shared login on removal and restoring a participant. Checks covered desktop and a 375-pixel mobile viewport.
- A separate run used 300 synthetic teams and 1,500 participants. All 1,500 test clients loaded the login page, authenticated with CSRF enabled and read the live endpoint. Up to 12 clients ran concurrently. The run took 193 seconds with median login POST time 0.99 seconds and p95 2.35 seconds. This measured local Django and PostgreSQL with in-process requests. No external network, Supabase hosting, production Redis or real Google services were involved. It does not establish a capacity of 1,500 simultaneous users.

## Previous Google staff release

The complete test suite passed on local PostgreSQL with 63 tests. The SQLite run passed 57 tests and skipped 6 database-specific cases. Django reported no model changes. Tests used synthetic data and no external accounts.

- All three staff roles signed in to their intended pages. The approval form required only a Google address and a role. No password or email job was generated.
- Tests covered admin-only approval, unapproved contacts, mismatched subjects, address collisions, disabled accounts, role restrictions, CSRF, login separation, password fallback, revocation and simultaneous first sign-ins.
- Offline signed test tokens passed through the Google authentication library with a local test public key. Incorrect audience, issuer and expiry were rejected. Other cases simulated Google responses.
- Chromium exercised admin approval, simulated judge sign-in, access revocation and a mobile layout at 375 pixels. A real Google login on the authorised origin remains a deployment check.

## Earlier team registration verification

All checks used synthetic data on isolated local databases. Google token responses were simulated. No messages were sent, and no live Supabase or Google account was used.

| Check | Result |
|---|---|
| Django checks | No system check issues and no new migrations relative to 0004 |
| PostgreSQL suite | 50 passed including two simultaneous registrations competing for the same team name or verified email |
| SQLite suite | 45 passed and 5 database-specific cases skipped |
| Chromium | Simulated Google registration, team creation, shared login, distinct password management permissions and no horizontal overflow at desktop and 375 px widths |
| Account protection | Wrong nonce, expired verification, CSRF errors, duplicate accounts and unverified changes blocked. Legacy team credentials, lead Google login, admin reset, certificate caching and outage handling covered |
| Registration batch | 300 different lead registrations with four additional members each produced 300 linked identities, 300 teams, 1,500 participant records and zero email jobs |
| Batch method | Eight concurrent Django test clients, local PostgreSQL, standard PBKDF2 password hashing, CSRF enforced, local cache and simulated Google responses. The batch finished in about 29 seconds in this test environment |

This batch measures application behavior with eight concurrent clients. It does not establish performance for 1,500 simultaneous logins. Check the actual Google web origin and a separate lead identity, deployed HTTPS, Redis, Cloudflare, Supabase connection limits and peak traffic in staging before opening registration. Never put load test records into the live event.
