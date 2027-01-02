# Shasthra 2027 on Render

This branch targets the existing event. The example uses one free web service and one private free Key Value instance in Singapore. The database stays in Supabase. Neither service stores private files durably. New submissions require a GitHub repository and a deployed website. Historical laptop uploads are not included.

## First launch

1. Confirm the latest Windows member update is installed with migration 0005 and a current private database backup. The host checks the schema at startup. It never creates accounts or seeds event data. The start script adds the nullable website column and any pending room tables.
2. Open the [Render deployment](https://render.com/deploy?repo=https://github.com/yuvrajsharma9465/shasthra-2027/tree/deploy-render). Select your own workspace. Check that both listed plans are Free before applying. A workspace can have only one free Key Value instance. Stop if the interface offers a paid replacement.
3. Enter the existing Supabase database password only in the private PGPASSWORD field. Use the raw password rather than a connection string. Keep it out of source control, chat, screenshots and logs. The existing public project reference and Google web client ID identify this event. Forks must use their own configuration.
4. Wait until the status is Live. Copy the exact HTTPS origin from the service. Add that origin without a trailing slash to **Authorized JavaScript origins** on the corresponding web client in Google Auth Platform. Keep the local origin. Never put a client secret into this application.
5. Check /healthz/ for a 204 response, then open /login/ in a private window. Test staff Google login, a separate test team's sign-in and assigned reviewer visibility before sharing the link. Keep the URL private while testing.

## Operation

The static build does not contact the database. Startup checks the schema, event, admin and shared cache. If a check fails, inspect the named step in the private Render log. The start command runs `check_portal --install-rooms`. Only forward migration `operations.0007_team_website`, optionally preceded by `operations.0006_rooms`, can run, in one transaction after checking the administrator and cache. New tables have row-level security enabled with no anonymous or authenticated API grants. Any other migration plan stops the launch and requires a separate backed-up upgrade. Running `check_portal` on its own is read-only. Do not run the demo launchers or seed commands on the server. Keep the generated secret stable across redeploys. A new signing key requires a fresh login.

Render terminates HTTPS and provides upstream DDoS protection. No custom domain or additional tunnel is needed for this deployment. Only the service's exact onrender.com host is allowed. Sessions use secure, host-only cookies. Private pages and live data are not shared-cacheable. The owner console requires staff sign-in. Supabase uses transaction pooling on port 6543 and verify-full with the [official public CA](https://github.com/supabase/cli/blob/a18f5ac581395b92690d34a559d707a55378c3f7/apps/cli/src/command-internal/supabase-ca-templates/prod-ca-2021.ts). Use the separate session pooler for administrative operations.

This free setup is for rehearsals and staggered sign-in. There is no guarantee of 2,000 simultaneous logins. One process uses six request threads. At most two protected sign-in or registration posts run at once. Excess attempts get HTTP 429 and Retry-After. Teams should sign in well before the event in separate groups. Participant sessions last up to seven days, staff sessions eight hours. The participant live interval is 90 seconds with jitter and pauses when the page is hidden. Staff use shorter intervals. Avoid refreshing repeatedly.

Keep an eye on request latency, errors, free compute hours, Redis memory, Supabase connections and storage. Render can suspend idle free web services. A cold start can take about a minute. Free cache restarts clear counters and cached values. PostgreSQL retains the underlying sessions and application data. Stop accepting new sign-ups or submissions from Event settings if the event schedule requires it. To take the site offline, suspend the web service in Render. Never expose DEBUG or the local development server.

Reference links include [free service limits](https://render.com/docs/free), [Render DDoS protection](https://render.com/docs/ddos-protection) and [Supabase SSL](https://supabase.com/docs/guides/platform/ssl-enforcement).
