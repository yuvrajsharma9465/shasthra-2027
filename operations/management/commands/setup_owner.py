"""Interactive bootstrap. No default or web-claimable administrator."""

from datetime import timedelta
from getpass import getpass

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from operations.models import Checkpoint, Event, Membership

User = get_user_model()


class Command(BaseCommand):
    help = "Set the first owner password locally. Does nothing after setup."

    def handle(self, *args, **options):
        event = Event.objects.filter(slug=settings.EVENT_SLUG).first()
        if event and event.is_demo != settings.DEMO:
            raise CommandError("Select the correct event database before setup.")
        if (
            event
            and Membership.objects.filter(
                event=event, role="admin", user__is_active=True, user__is_superuser=True
            ).exists()
        ):
            self.stdout.write("Owner set up. Choose Organising committee to sign in.")
            return
        self.stdout.write(
            "First launch: set your private Shasthra owner password. Characters stay hidden."
        )
        username = "admin"
        while not username or User.objects.filter(username=username).exists():
            username = input("Choose an unused owner username: ").strip()
        owner = User(
            username=username,
            first_name="Event",
            last_name="Admin",
            is_staff=True,
            is_superuser=True,
        )
        owner.full_clean(exclude=["password"])
        self.stdout.write(f"Owner username: {username}")
        while True:
            password = getpass("New admin password (8+ characters): ")
            try:
                validate_password(password, owner)
            except ValidationError as error:
                self.stderr.write(" ".join(error.messages))
                continue
            if password == getpass("Confirm password: "):
                break
            self.stderr.write("Passwords did not match. Try again.")
        owner.set_password(password)
        with transaction.atomic():
            event, _ = Event.objects.get_or_create(
                slug=settings.EVENT_SLUG,
                defaults={"name": "Shasthra 2027", "is_demo": settings.DEMO},
            )
            now = timezone.now()
            Checkpoint.objects.get_or_create(
                event=event, defaults={"opens": now, "closes": now + timedelta(days=365)}
            )
            owner.save()
            Membership.objects.create(event=event, role="admin", user=owner)
        self.stdout.write(self.style.SUCCESS("Owner ready. Sign in through Organising committee."))
