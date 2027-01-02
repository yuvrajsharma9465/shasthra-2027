"""Small authenticated, role-scoped change notifications; no public subscriptions."""

import hashlib
import json

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, Max
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET
from redis.exceptions import RedisError

from .access import portal
from .guard import LimiterUnavailable
from .models import Assignment, Attendance, Audit, Evaluation, MentorNote, Participant, Room, Team


def digest(value):
    return hashlib.sha256(json.dumps(value, default=str, sort_keys=True).encode()).hexdigest()


def revision(request):
    try:
        return _revision(request)
    except RedisError as exc:
        raise LimiterUnavailable from exc


def _revision(request):
    event = request.gate.event
    gate = request.gate
    team = getattr(request, "my_team", None)
    member = getattr(request, "member", None)
    role = member.role if member else "participant"
    scope = str(team.pk) if team else str(member.pk) if role in ("mentor", "judge") else "event"
    key = f"live:v1:{event.pk}:{role}:{scope}"
    # Auth and role checks run before this cache is consulted. No private values
    # are sent to other team accounts, and no protected HTML is cached.
    version = cache.get(key)
    if version is None:
        if team:
            state = list(
                Team.objects.filter(pk=team.pk).values(
                    "name",
                    "track",
                    "placement__room__name",
                    "placement__room__location",
                    "project",
                    "submission",
                    "website",
                    "summary",
                    "submitted_at",
                )
            )
            state += list(
                Participant.objects.filter(event=event, team=team)
                .order_by("pk")
                .values(
                    "id",
                    "name",
                    "registration",
                )
            )
            state += list(
                Attendance.objects.filter(
                    checkpoint=gate, participant__team=team, participant__deleted_at__isnull=True
                )
                .order_by("pk")
                .values("id", "participant_id")
            )
            state += list(
                Assignment.objects.filter(
                    team=team,
                    staff__event=event,
                    staff__role="mentor",
                    staff__deleted_at__isnull=True,
                    active=True,
                    staff__user__is_active=True,
                )
                .order_by("pk")
                .values(
                    "id",
                    "staff__user__first_name",
                    "staff__user__last_name",
                    "staff__user__username",
                )
            )
            state.append(
                Evaluation.objects.filter(
                    assignment__team=team, submitted_at__isnull=False
                ).exists()
            )
        elif role in ("mentor", "judge"):
            assigned = Assignment.objects.filter(staff=member, team__event=event, active=True)
            state = list(
                assigned.order_by("pk").values(
                    "id",
                    "team__name",
                    "team__track",
                    "team__placement__room__name",
                    "team__placement__room__location",
                    "team__project",
                    "team__website",
                    "team__submission",
                    "team__submitted_at",
                    "evaluation__version",
                    "evaluation__submitted_at",
                )
            )
            if role == "mentor":
                mine = Room.objects.filter(event=event, duties__staff=member, duties__role=role)
                state.append(
                    list(
                        mine.order_by("pk", "placements__team_id").values_list(
                            "pk",
                            "name",
                            "location",
                            "placements__team_id",
                            "placements__team__name",
                        )
                    )
                )
                state.append(
                    list(
                        Room.objects.filter(
                            pk__in=mine,
                            duties__staff__event=event,
                            duties__staff__deleted_at=None,
                            duties__staff__user__is_active=True,
                        )
                        .order_by("pk", "duties__staff_id")
                        .values_list(
                            "pk",
                            "duties__role",
                            "duties__staff_id",
                            "duties__staff__user__first_name",
                            "duties__staff__user__last_name",
                        )
                    )
                )
            state.append(
                MentorNote.objects.filter(
                    assignment__team_id__in=assigned.values("team_id"),
                    assignment__staff__event=event,
                ).aggregate(last=Max("pk"), n=Count("pk"))
            )
        else:
            teams = Team.objects.filter(event=event)
            state = [
                teams.aggregate(
                    n=Count("pk"),
                    latest=Max("submitted_at"),
                ),
                Participant.objects.filter(event=event).aggregate(n=Count("pk"), last=Max("pk")),
                Attendance.objects.filter(
                    checkpoint=gate, participant__event=event, participant__deleted_at__isnull=True
                ).aggregate(n=Count("pk"), last=Max("pk")),
                Audit.objects.filter(actor__event=event).aggregate(last=Max("pk")),
            ]
        version = digest(state)
        cache.set(key, version, timeout=getattr(settings, "TEAM_REVISION_TTL", 5) if team else 5)
    # Gate and announcement are current even if a cached revision is used.
    return {
        "revision": digest(
            [
                version,
                event.registration_open,
                event.submissions_open,
                event.announcement,
                gate.pk,
                gate.opens,
                gate.closes,
                gate.is_open,
            ]
        ),
        "announcement": event.announcement,
        "open": gate.is_open,
        "interval": settings.SHASTHRA_LIVE_SECONDS if role == "participant" else 12,
    }


@portal
@require_GET
def status(request):
    result = revision(request)
    etag = '"' + result["revision"] + '"'
    if request.headers.get("If-None-Match") == etag:
        response = HttpResponse(status=304)
    else:
        response = JsonResponse(result)
    response["ETag"] = etag
    return response
