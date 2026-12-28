"""Shared transactional writes for the dashboard and scanner."""

import csv
import hashlib
import io
import secrets

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Assignment, Attendance, Audit, Evaluation, Participant, Team


def log(actor, action, subject):
    Audit.objects.create(actor=actor, action=action, subject=str(subject)[:180])


def digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@transaction.atomic
def issue_badge(actor, person_id):
    if actor.role != "admin":
        raise PermissionDenied
    person = Participant.objects.select_for_update().get(pk=person_id, event=actor.event)
    token = secrets.token_urlsafe(32)
    person.badge_digest = digest(token)
    person.save(update_fields=["badge_digest"])
    log(actor, "Issued badge", person.registration)
    return token


@transaction.atomic
def check_in(actor, gate, *, token=None, person_id=None, reason="", arrived_at=None):
    if actor.role != "coordinator" or actor.event_id != gate.event_id:
        raise PermissionDenied
    now = timezone.now()
    if token is not None:
        if not gate.is_open:
            raise ValidationError("The check-in window is closed.")
        if not isinstance(token, str) or len(token) != 43:
            raise ValidationError("Invalid badge. Scan a Shasthra QR code.")
        lookup = {"badge_digest": digest(token)}
        method, reason, arrived_at = "qr", "", now
    else:
        reason = reason.strip()
        if not reason or len(reason) > 180:
            raise ValidationError("Enter a reason of up to 180 characters.")
        if arrived_at is None and not gate.is_open:
            raise ValidationError("Use the recorded arrival time for a paper check-in.")
        arrived_at = arrived_at or now
        if not gate.opens <= arrived_at < gate.closes or arrived_at > now:
            raise ValidationError(
                "Arrival must be inside the checkpoint window and not in the future."
            )
        lookup, method = {"pk": person_id}, "manual"
    # Lock the participant, not the entire checkpoint. A concurrent badge reissue
    # cannot invalidate the token between validation and the attendance write.
    person = Participant.objects.select_for_update().filter(event=actor.event, **lookup).first()
    if person is None:
        raise ValidationError("Badge or participant not found in this event.")
    visit, created = Attendance.objects.get_or_create(
        participant=person,
        checkpoint=gate,
        defaults=dict(method=method, operator=actor, arrived_at=arrived_at, reason=reason),
    )
    if created:
        log(actor, f"Checked in by {visit.get_method_display()}", person.registration)
    return visit, created


MAX_ROLL_CALL = 100


@transaction.atomic
def mark_present(actor, gate, participant_ids):
    """Confirm only selected arrivals. QR and manual writes lock the same participants."""
    if actor.role != "coordinator" or actor.event_id != gate.event_id:
        raise PermissionDenied
    if not gate.is_open:
        raise ValidationError("Check-in is closed. No changes saved.")
    if not 1 <= len(participant_ids) <= MAX_ROLL_CALL:
        raise ValidationError(f"Select between 1 and {MAX_ROLL_CALL} participants per save.")
    ids = set(participant_ids)
    # Different coordinators can submit overlapping sets in any order. Always take
    # row locks in primary-key order. Do not lock the shared checkpoint.
    people = list(
        Participant.objects.select_for_update()
        .filter(event=actor.event, pk__in=ids)
        .order_by("pk")
        .only("pk", "registration")
    )
    if len(people) != len(ids):
        raise ValidationError("The roster has changed. Refresh and verify your selection.")
    existing = set(
        Attendance.objects.filter(checkpoint=gate, participant_id__in=ids).values_list(
            "participant_id", flat=True
        )
    )
    new = [person for person in people if person.pk not in existing]
    now = timezone.now()
    Attendance.objects.bulk_create(
        [
            Attendance(
                participant=p,
                checkpoint=gate,
                operator=actor,
                method="manual",
                reason="In-person roll call",
                arrived_at=now,
            )
            for p in new
        ]
    )
    Audit.objects.bulk_create(
        [Audit(actor=actor, action="Checked in by Manual", subject=p.registration) for p in new]
    )
    return [p.pk for p in new], sorted(existing)


@transaction.atomic
def save_scores(
    actor, assignment_id, *, version, final, innovation, execution, impact, feedback=""
):
    if actor.role != "judge":
        raise PermissionDenied
    item = Assignment.objects.select_for_update(of=("self",)).get(
        pk=assignment_id,
        staff=actor,
        active=True,
        team__event=actor.event,
    )
    team = Team.objects.select_for_update().get(pk=item.team_id)
    if not team.project:
        raise ValidationError("There is no project to evaluate yet.")
    existing = Evaluation.objects.filter(assignment=item).first()
    if existing and existing.submitted_at:
        raise ValidationError("This score is final.")
    if version != (existing.version if existing else 0):
        raise ValidationError(
            "This draft changed in another tab. Reload to see the latest version."
        )
    score = existing or Evaluation(assignment=item)
    score.version = version + 1
    score.innovation, score.execution, score.impact = innovation, execution, impact
    score.feedback = feedback
    score.submitted_at = timezone.now() if final else None
    score.full_clean()
    score.save()
    log(actor, "Submitted scores" if final else "Saved draft", team.name)
    return score


@transaction.atomic
def import_roster(actor, upload):
    if actor.role != "admin":
        raise PermissionDenied
    if not upload or upload.size > 2_000_000:
        raise ValidationError("Select a CSV file up to 2 MB.")
    teams = {t.name: t for t in Team.objects.filter(event=actor.event)}
    known = set(
        Participant.objects.filter(event=actor.event).values_list("registration", flat=True)
    )
    try:
        reader = csv.DictReader(io.StringIO(upload.read().decode("utf-8-sig")), strict=True)
        if reader.fieldnames != ["registration", "name", "team"]:
            raise ValidationError("Use these CSV headers in order: registration,name,team")
        entries = []
        for i, row in enumerate(reader, start=2):
            reg, name, team = [(row.get(k) or "").strip() for k in reader.fieldnames]
            reg = reg.upper()
            if len(entries) >= 5000:
                raise ValidationError("Split your roster into files of 5,000 rows or fewer.")
            if (
                None in row
                or not reg
                or not name
                or len(name) > 90
                or len(reg) > 32
                or "\x00" in reg + name
            ):
                raise ValidationError(f"Row {i}: check the ID and name.")
            if reg in known:
                raise ValidationError(f"Row {i}: duplicate registration ID.")
            if team and team not in teams:
                raise ValidationError(
                    f"Row {i}: create the team first, or leave the team column blank."
                )
            known.add(reg)
            entries.append(
                Participant(event=actor.event, registration=reg, name=name, team=teams.get(team))
            )
    except (UnicodeError, csv.Error):
        raise ValidationError("Use a valid UTF-8 CSV file.")
    if not entries:
        raise ValidationError("The file has no participants.")
    Participant.objects.bulk_create(entries, batch_size=200)
    log(actor, "Imported roster", f"{len(entries)} participants")
    return len(entries)
