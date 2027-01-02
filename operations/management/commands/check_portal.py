"""Boot checks and an opt-in, narrowly scoped room installation."""

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor

from operations.models import Event, Membership


def install_rooms():
    # Concurrent starts serialize here. No broad migrate on a production database.
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '5s'")
            cursor.execute("SET LOCAL statement_timeout = '20s'")
            cursor.execute("SELECT pg_advisory_xact_lock(2027, 6006)")
        executor = MigrationExecutor(connection)
        targets = executor.loader.graph.leaf_nodes()
        plan = executor.migration_plan(targets)
        if not plan:
            return False
        steps = [(step.app_label, step.name, backwards) for step, backwards in plan]
        allowed = [("operations", "0006_rooms", False), ("operations", "0007_team_website", False)]
        if steps not in (allowed, allowed[1:]):
            raise CommandError("Unexpected migration plan. No changes made.")
        executor.migrate(targets, plan=plan)
        if MigrationExecutor(connection).migration_plan(targets):
            raise CommandError("Room installation was not recorded.")
    return True


class Command(BaseCommand):
    help = "Confirm the event schema, an active admin and shared cache."

    def add_arguments(self, parser):
        parser.add_argument(
            "--install-rooms",
            action="store_true",
            help="Allow only pending room tables and the optional project website column.",
        )

    def handle(self, *args, **kwargs):
        if settings.DEBUG or connection.vendor != "postgresql" or not settings.REDIS_URL:
            raise CommandError("Production requires PostgreSQL and a shared cache with DEBUG off.")
        try:
            executor = MigrationExecutor(connection)
            pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
            if pending and not kwargs.get("install_rooms"):
                raise CommandError(
                    "Pending migrations. Back up and run the local member update before deploying."
                )
            event = Event.objects.filter(
                slug=settings.EVENT_SLUG, active=True, is_demo=False
            ).first()
            if (
                not event
                or not Membership.objects.filter(
                    event=event, role="admin", user__is_active=True
                ).exists()
            ):
                raise CommandError(
                    "An active non-demo event with an existing administrator is required."
                )
            cache.get("deployment:probe")
            if pending and install_rooms():
                self.stdout.write("Project website schema ready.")
            from operations.models import Room, RoomDuty, TeamRoom

            for model in (Room, RoomDuty, TeamRoom):
                model.objects.exists()
        except CommandError:
            raise
        except Exception:
            raise CommandError(
                "Could not verify the database or cache. Check private connection settings and TLS."
            ) from None
        finally:
            connection.close()
        self.stdout.write("Event, admin, schema and shared cache checks passed.")
