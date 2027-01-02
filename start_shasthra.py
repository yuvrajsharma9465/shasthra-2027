"""Run the local portal on the configured Supabase database. Confirm the one-time member update before applying it."""

import os
import re
import sys
import warnings
from getpass import GetPassWarning, getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def configuration():
    # Never execute a batch file or load stored passwords from it.
    config = {}
    cmd = ROOT / "Start-Supabase.cmd"
    if cmd.is_file():
        for line in cmd.read_text(encoding="utf-8-sig").splitlines():
            m = re.fullmatch(
                r'set\s+"(PGDATABASE|PGHOST|PGPORT|PGUSER|GOOGLE_CLIENT_ID)=([^"]*)"',
                line.strip(),
                re.I,
            )
            if m:
                config[m[1].upper()] = m[2].strip()
    for k in ("PGDATABASE", "PGHOST", "PGPORT", "PGUSER", "GOOGLE_CLIENT_ID"):
        if not config.get(k) and os.getenv(k):
            config[k] = os.environ[k].strip()
    if (
        config.get("PGDATABASE") != "postgres"
        or config.get("PGPORT") != "5432"
        or not re.fullmatch(r"[a-z0-9-]+\.pooler\.supabase\.com", config.get("PGHOST", ""))
        or not re.fullmatch(r"postgres\.[a-z0-9]+", config.get("PGUSER", ""))
    ):
        raise SystemExit("Check the Supabase session pooler settings in Start-Supabase.cmd.")
    cert = Path(
        os.environ.get("PGSSLROOTCERT") or Path.home() / "Downloads" / "prod-ca-2021.crt"
    ).expanduser()
    if not cert.is_file():
        raise SystemExit(
            "Select the Supabase CA certificate by setting PGSSLROOTCERT to its full path."
        )
    config.update(
        PGSSLMODE="verify-full",
        PGSSLROOTCERT=str(cert.resolve()),
        SHASTHRA_DEMO="0",
        DJANGO_SETTINGS_MODULE="config.settings",
    )
    return config


def prepare_members(connection):
    """Only the expected additive migration is offered, after explicit confirmation."""
    from django.db import transaction
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    targets = executor.loader.graph.leaf_nodes()
    plan = executor.migration_plan(targets)
    if not plan:
        return
    expected = [("operations", "0005_member_recovery", False), ("operations", "0006_rooms", False)]
    expected.append(("operations", "0007_team_website", False))
    steps = [(migration.app_label, migration.name, backwards) for migration, backwards in plan]
    if steps not in (expected, expected[1:], expected[2:]):
        raise SystemExit(
            "Unexpected migration plan. Check the release first. No database changes made."
        )
    print("This adds a project website field and pending room or member recovery updates.")
    print("Make a fresh private database backup first. No existing members will be removed.")
    if (
        input(
            "After checking your backup, type MIGRATE to continue or press Enter to stop: "
        ).strip()
        != "MIGRATE"
    ):
        raise SystemExit("Cancelled. No database changes made.")
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '5s'")
        executor.migrate(targets, plan=plan)
    if MigrationExecutor(connection).migration_plan(targets):
        raise SystemExit("Migration check failed. Stop and review the database status.")
    print("Project website update 0007 applied.")


def main():
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    os.environ.update(configuration())
    if "--check" in sys.argv:
        print("Supabase settings and certificate file found. No database connection was made.")
        return
    if len(sys.argv) != 1 or not sys.stdin.isatty():
        raise SystemExit("Run start_shasthra.py in an interactive terminal without options.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        password = getpass("Supabase database password (hidden): ")
    if not password:
        raise SystemExit("A database password is required.")
    os.environ["PGPASSWORD"] = password
    import django

    django.setup()
    from django.conf import settings
    from django.core.management import execute_from_command_line
    from django.db import DatabaseError, connection

    from operations.models import Event

    if (
        not settings.DEBUG
        or connection.vendor != "postgresql"
        or connection.settings_dict["HOST"] != os.environ["PGHOST"]
    ):
        raise SystemExit(
            "This launcher requires local development mode and the configured PostgreSQL database."
        )
    try:
        event = Event.objects.filter(slug=settings.EVENT_SLUG, active=True, is_demo=False).first()
        if not event:
            raise SystemExit("The active Shasthra event was not found.")
        print("Supabase PostgreSQL OK | event found")
        prepare_members(connection)
        print(
            "Google sign-in configured"
            if (settings.GOOGLE_CLIENT_ID or event.google_client_id)
            else "Set the Google Web client ID in Event settings to enable new registrations."
        )
    except DatabaseError as exc:
        raise SystemExit(
            f"Database operation failed ({type(exc).__name__}). Check migration status, network and database access."
        ) from None
    finally:
        connection.close()
    print("Local portal | Ctrl+C to stop | http://127.0.0.1:8000/")
    execute_from_command_line(["manage.py", "runserver", "127.0.0.1:8000", "--noreload"])


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError, GetPassWarning):
        sys.exit("Stopped.")
