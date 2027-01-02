import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Event(models.Model):
    name = models.CharField(max_length=90)
    slug = models.SlugField(unique=True)
    is_demo = models.BooleanField(default=False, editable=False)
    active = models.BooleanField(default=True)
    registration_open = models.BooleanField(default=True)
    submissions_open = models.BooleanField(default=True)
    announcement = models.CharField(max_length=500, blank=True)
    google_client_id = models.CharField(max_length=250, blank=True)

    def __str__(self):
        return self.name


class CurrentMembers(models.Manager):
    """Roster and permission lookups exclude deleted entries by default."""

    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class Membership(models.Model):
    deleted_at = models.DateTimeField(null=True, editable=False)
    access_version = models.UUIDField(null=True, editable=False)
    objects = CurrentMembers()
    all_objects = models.Manager()

    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        COORDINATOR = "coordinator", "Coordinator"
        JUDGE = "judge", "Judge"
        MENTOR = "mentor", "Mentor"

    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=16, choices=Role.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "event"], name="one_role_per_event")]

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.get_role_display()})"


class GoogleIdentity(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="google_identity"
    )
    subject = models.CharField(max_length=255, unique=True)
    email = models.EmailField()

    def __str__(self):
        return self.email


def private_project_path(instance, filename):
    return f"projects/{instance.event_id}/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


class Team(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    track = models.CharField(max_length=60)
    project = models.CharField(max_length=120, blank=True)
    submission = models.URLField(blank=True)
    website = models.URLField(max_length=2048, blank=True, null=True)
    login_user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="participant_team",
        editable=False,
    )

    @staticmethod
    def login_prefix(event_id):
        return f"s27login_{event_id}_"

    @classmethod
    def login_key(cls, event_id, username):
        return cls.login_prefix(event_id) + username.lower()

    @property
    def shared_username(self):
        if self.login_user_id and self.login_user.username.startswith(
            self.login_prefix(self.event_id)
        ):
            return self.login_user.username.removeprefix(self.login_prefix(self.event_id))
        return self.name

    # Historical columns from 0003, retained for installed databases.
    class MailStatus(models.TextChoices):
        NONE = "", "Not emailed"
        PENDING = "pending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        USED = "used", "Activated"

    mail_status = models.CharField(
        max_length=10, choices=MailStatus.choices, blank=True, default="", editable=False
    )
    temporary_until = models.DateTimeField(null=True, blank=True, editable=False)

    @property
    def password_expired(self):
        return bool(self.temporary_until and self.temporary_until <= timezone.now())

    summary = models.TextField(max_length=3000, blank=True)
    project_file = models.FileField(upload_to=private_project_path, blank=True)
    submitted_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "name"], name="event_team_name")]

    def __str__(self):
        return self.name


class Participant(models.Model):
    deleted_at = models.DateTimeField(null=True, editable=False)
    objects = CurrentMembers()
    all_objects = models.Manager()

    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    team = models.ForeignKey(
        Team, on_delete=models.PROTECT, related_name="members", null=True, blank=True
    )
    registration = models.CharField(max_length=32)
    name = models.CharField(max_length=90)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "registration"], name="event_registration")
        ]
        indexes = [models.Index(fields=["event", "name"])]

    def clean(self):
        if self.team_id and self.team.event_id != self.event_id:
            raise ValidationError("Choose a team in this event.")

    def __str__(self):
        return f"{self.registration} · {self.name}"


class Checkpoint(models.Model):
    event = models.OneToOneField(Event, on_delete=models.CASCADE)
    name = models.CharField(max_length=80, default="Main entrance")
    opens = models.DateTimeField()
    closes = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(closes__gt=F("opens")), name="valid_window")
        ]

    @property
    def is_open(self):
        return self.event.active and self.opens <= timezone.now() < self.closes

    def __str__(self):
        return f"{self.event} · {self.name}"


class Attendance(models.Model):
    participant = models.ForeignKey(Participant, on_delete=models.PROTECT, related_name="visits")
    checkpoint = models.ForeignKey(Checkpoint, on_delete=models.PROTECT, related_name="visits")
    operator = models.ForeignKey(Membership, on_delete=models.PROTECT)
    method = models.CharField(
        max_length=10, choices=[("qr", "Historical check-in"), ("manual", "Manual")]
    )
    reason = models.CharField(max_length=180, blank=True)
    arrived_at = models.DateTimeField(default=timezone.now)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["checkpoint", "participant"], name="one_arrival"),
            models.CheckConstraint(
                condition=Q(method="qr") | (Q(method="manual") & ~Q(reason="")),
                name="manual_requires_reason",
            ),
        ]
        indexes = [models.Index(fields=["checkpoint", "-arrived_at"])]


class Assignment(models.Model):
    active = models.BooleanField(default=True)
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="assignments")
    staff = models.ForeignKey(Membership, on_delete=models.PROTECT, related_name="assignments")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["team", "staff"], name="one_assignment")]

    def clean(self):
        if (
            self.team_id
            and self.staff_id
            and (
                self.team.event_id != self.staff.event_id
                or self.staff.role not in ("judge", "mentor")
            )
        ):
            raise ValidationError("Select a judge or mentor from this event.")

    def __str__(self):
        return f"{self.team} · {self.staff}"


CRITERIA = ("innovation", "execution", "impact")


class Evaluation(models.Model):
    assignment = models.OneToOneField(
        Assignment, on_delete=models.PROTECT, related_name="evaluation"
    )
    innovation = models.PositiveSmallIntegerField(validators=[MaxValueValidator(10)])
    execution = models.PositiveSmallIntegerField(validators=[MaxValueValidator(10)])
    impact = models.PositiveSmallIntegerField(validators=[MaxValueValidator(10)])
    feedback = models.CharField(max_length=800, blank=True)
    version = models.PositiveIntegerField(default=1)
    submitted_at = models.DateTimeField(null=True, blank=True)

    @property
    def total(self):
        return sum(getattr(self, field) for field in CRITERIA)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(innovation__lte=10, execution__lte=10, impact__lte=10),
                name="score_range",
            )
        ]


class MentorNote(models.Model):
    assignment = models.ForeignKey(Assignment, on_delete=models.PROTECT, related_name="notes")
    body = models.TextField(max_length=1200)
    created_at = models.DateTimeField(auto_now_add=True)


class Audit(models.Model):
    actor = models.ForeignKey(Membership, on_delete=models.PROTECT)
    action = models.CharField(max_length=80)
    subject = models.CharField(max_length=180)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class MailJob(models.Model):
    """Retired table from 0004. No worker or new jobs. Keep historical data intact."""

    team = models.OneToOneField(Team, on_delete=models.CASCADE, related_name="mail_job")
    payload = models.TextField(editable=False)
    available_at = models.DateTimeField(default=timezone.now, db_index=True)
    expires_at = models.DateTimeField()
    claim = models.CharField(max_length=32, blank=True, default="")
    attempts = models.PositiveSmallIntegerField(default=0)


class Room(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="rooms")
    name = models.CharField(max_length=60)
    location = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [
            models.UniqueConstraint(
                models.functions.Lower("name"), "event", name="room_name_per_event"
            )
        ]

    def __str__(self):
        return self.name


class TeamRoom(models.Model):
    team = models.OneToOneField(Team, related_name="placement", on_delete=models.CASCADE)
    room = models.ForeignKey(Room, related_name="placements", on_delete=models.CASCADE)


class RoomDuty(models.Model):
    """Logistics only. Project review permissions come from Assignment."""

    room = models.ForeignKey(Room, related_name="duties", on_delete=models.CASCADE)
    staff = models.ForeignKey(Membership, related_name="room_duties", on_delete=models.CASCADE)
    role = models.CharField(
        max_length=16, choices=[("mentor", "Mentor"), ("coordinator", "Coordinator")]
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["room", "staff"], name="unique_room_duty"),
            models.UniqueConstraint(
                fields=["staff"], condition=Q(role="coordinator"), name="coordinator_home_room"
            ),
            models.CheckConstraint(
                condition=Q(role__in=("mentor", "coordinator")), name="room_staff_role"
            ),
        ]
