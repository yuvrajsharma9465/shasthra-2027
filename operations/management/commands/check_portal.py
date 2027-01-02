"""Read-only boot checks for the existing hosted event."""

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from operations.models import Event, Membership


class Command(BaseCommand):
    help = "Confirm the event schema, an active admin and shared cache. Never run migrations."

    def handle(self, *args, **kwargs):
        if settings.DEBUG or connection.vendor != "postgresql" or not settings.REDIS_URL:
            raise CommandError("Production requires PostgreSQL and a shared cache with DEBUG off.")
        try:
            executor = MigrationExecutor(connection)
            if executor.migration_plan(executor.loader.graph.leaf_nodes()):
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
        except CommandError:
            raise
        except Exception:
            raise CommandError(
                "Could not verify the database or cache. Check private connection settings and TLS."
            ) from None
        finally:
            connection.close()
        self.stdout.write("Event, admin, schema and shared cache checks passed.")
