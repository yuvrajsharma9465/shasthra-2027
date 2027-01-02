"""Review and remove a single event team, including its private login."""

from functools import partial

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, OperationalError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .access import staff, valid_staff_session
from .live import digest
from .member_actions import refresh_roster
from .models import (
    Assignment,
    Attendance,
    Evaluation,
    GoogleIdentity,
    Membership,
    MentorNote,
    Participant,
    Team,
    TeamRoom,
)
from .services import log
from .views import page

SALT = "shasthra.remove-team.v1"


def review(actor, pk, lock=False):
    # Lock the parent before reading dependents. Never silently cascade into
    # another event, or delete a user with staff privileges or staff history.
    def guard(rows):
        return rows.select_for_update(nowait=True, of=("self",)) if lock else rows

    def records(rows, *fields):
        return list(guard(rows).order_by("pk").values("pk", *fields))

    team = get_object_or_404(guard(Team.objects.all()), event_id=actor.event_id, pk=pk)
    account = None
    identity = []
    if team.login_user_id:
        account = get_object_or_404(guard(get_user_model().objects.all()), pk=team.login_user_id)
        if (
            account.is_superuser
            or account.is_staff
            or account.pk == actor.user_id
            or Membership.all_objects.filter(user=account).exists()
            or account.groups.exists()
            or account.user_permissions.exists()
            or account.logentry_set.exists()
        ):
            raise PermissionDenied
        identity = records(GoogleIdentity.objects.filter(user=account), "subject", "email")
        team.login_user = account

    seats = records(TeamRoom.objects.filter(team=team), "room_id", "room__event_id", "room__name")
    if any(seat["room__event_id"] != actor.event_id for seat in seats):
        raise PermissionDenied
    members = records(
        Participant.all_objects.filter(team=team), "event_id", "name", "registration", "deleted_at"
    )
    visits = records(
        Attendance.objects.filter(participant__team=team),
        "checkpoint__event_id",
        "operator__event_id",
        "participant_id",
        "arrived_at",
        "method",
        "reason",
    )
    assignments = records(
        Assignment.objects.filter(team=team), "staff_id", "staff__role", "staff__event_id", "active"
    )
    if (
        any(p["event_id"] != actor.event_id for p in members)
        or any(a["staff__event_id"] != actor.event_id for a in assignments)
        or any(
            v["checkpoint__event_id"] != actor.event_id or v["operator__event_id"] != actor.event_id
            for v in visits
        )
    ):
        raise PermissionDenied
    scores = records(
        Evaluation.objects.filter(assignment__team=team),
        "version",
        "submitted_at",
        "innovation",
        "execution",
        "impact",
        "feedback",
    )
    notes = records(MentorNote.objects.filter(assignment__team=team), "body")
    summary = {
        "Members": len(members),
        "Check-ins": len(visits),
        "Projects": int(
            bool(
                team.project
                or team.submission
                or team.summary
                or team.project_file
                or team.submitted_at
            )
        ),
        "Assignments": len(assignments),
        "Scorecards": len(scores),
        "Mentor notes": len(notes),
    }
    # Only the fingerprint, never roster data, is included in the browser proof.
    fingerprint = digest(
        [
            actor.pk,
            actor.event_id,
            actor.user_id,
            actor.access_version,
            pk,
            team.name,
            team.track,
            team.project,
            team.summary,
            team.submission,
            team.website,
            team.submitted_at,
            team.project_file.name,
            team.login_user_id,
            identity,
            seats,
            (account.username, account.email, account.is_active) if account else None,
            members,
            visits,
            assignments,
            scores,
            notes,
        ]
    )
    return team, account, summary, assignments, fingerprint


def remove_private_file(storage, name):
    if not Team.objects.filter(project_file=name).exists():
        storage.delete(name)


@staff("admin")
@require_http_methods(["GET", "POST"])
def delete_team(request, pk):
    def stopped(reason, status):
        return render(
            request,
            "team_delete.html",
            {"title": "Team not deleted", "nav": "teams", "reason": reason, "review_pk": pk},
            status=status,
        )

    actor = request.member
    if request.method == "GET":
        team, account, counts, _, fingerprint = review(actor, pk)
        return page(
            request,
            "team_delete",
            "Delete team",
            "teams",
            team=team,
            username=team.shared_username if account else "",
            counts=counts,
            proof=signing.dumps(fingerprint, salt=SALT),
        )
    try:
        confirmed = signing.loads(request.POST.get("proof", ""), salt=SALT, max_age=600)
    except signing.BadSignature:
        return stopped("Confirmation missing or expired. Reopen the team.", status=400)

    try:
        with transaction.atomic():
            actor = get_object_or_404(
                Membership.objects.select_for_update(nowait=True, of=("self",)),
                pk=actor.pk,
                event_id=actor.event_id,
                event__active=True,
                user=request.user,
                user__is_active=True,
                role="admin",
            )
            if not valid_staff_session(request, actor):
                raise PermissionDenied
            team, account, counts, assignments, current = review(actor, pk, lock=True)
            if confirmed != current:
                return stopped("Team details changed. Reopen the team to review them.", status=409)
            if request.POST.get("team_name", "") != team.name:
                return stopped("Team name does not match. Nothing was deleted.", status=400)

            name = team.name
            attachment = team.project_file
            Attendance.objects.filter(participant__team=team).delete()
            Participant.all_objects.filter(team=team).delete()
            Evaluation.objects.filter(assignment__team=team).delete()
            MentorNote.objects.filter(assignment__team=team).delete()
            team.delete()  # Also drops assignments and any retired mail job.
            if account:
                account.delete()  # Removes only the team's Google binding and invalidates login.
            log(actor, "Deleted team", f"Team #{pk} · {name} · {counts['Members']} members")
            refresh_roster(request.gate)
            keys = [f"live:v1:{actor.event_id}:participant:{pk}"]
            keys.extend(
                f"live:v1:{actor.event_id}:{a['staff__role']}:{a['staff_id']}" for a in assignments
            )
            transaction.on_commit(partial(cache.delete_many, keys), robust=True)
            if attachment and attachment.name.startswith(f"projects/{actor.event_id}/"):
                transaction.on_commit(
                    partial(remove_private_file, attachment.storage, attachment.name), robust=True
                )
    except OperationalError as exc:
        if getattr(exc.__cause__, "sqlstate", None) not in {"55P03", "40P01"}:
            raise
        return stopped("Team is being updated. Reopen it and try again.", status=409)
    except IntegrityError:
        return stopped("Related records changed. Nothing was deleted. Reopen the team.", status=409)
    messages.success(request, f"{name} and its team records were deleted.")
    return redirect("teams")
