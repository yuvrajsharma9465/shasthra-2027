import csv
import io

from django.contrib import messages
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Avg, Case, CharField, Count, Exists, F, OuterRef, Q, Sum, When
from django.db.models.functions import TruncHour
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .access import staff
from .forms import ManualForm, PersonForm, ScoreForm, TeamForm
from .live import digest
from .models import (
    Assignment,
    Attendance,
    Audit,
    Evaluation,
    Membership,
    MentorNote,
    Participant,
    Team,
)
from .services import (
    MAX_ROLL_CALL,
    check_in,
    import_roster,
    log,
    mark_present,
    save_scores,
)


def page(request, template, title, nav, **data):
    return render(request, template + ".html", {"title": title, "nav": nav, **data})


def paginate(request, records, size=15):
    params = request.GET.copy()
    params.pop("page", None)
    return {
        "rows": Paginator(records, size).get_page(request.GET.get("page")),
        "filters": params.urlencode(),
    }


def roster(request):
    here = Attendance.objects.filter(participant=OuterRef("pk"), checkpoint=request.gate)
    return (
        Participant.objects.filter(event=request.member.event)
        .select_related("team")
        .annotate(present=Exists(here))
        .order_by("registration")
    )


def team_list(request):
    m = request.member
    teams = Team.objects.filter(event=m.event)
    if m.role in ("judge", "mentor"):
        teams = teams.filter(assignments__staff=m, assignments__active=True)
    return teams.order_by("name")


def my_work(m):
    return (
        Assignment.objects.filter(staff=m, team__event=m.event, active=True)
        .select_related("team", "evaluation")
        .annotate(note_count=Count("notes"))
        .order_by("team__name")
    )


def results(m):
    final = Evaluation.objects.filter(
        assignment__team__event=m.event,
        assignment__staff__event=m.event,
        submitted_at__isnull=False,
    )
    return (
        final.values(
            "assignment__team_id",
            name=F("assignment__team__name"),
            track=F("assignment__team__track"),
        )
        .annotate(score=Avg(F("innovation") + F("execution") + F("impact")), reviews=Count("id"))
        .order_by("-score", "name")
    )


def trend(visits):
    from datetime import timedelta

    end = timezone.localtime().replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(hours=23)
    counts = {
        v["hour"]: v["n"]
        for v in visits.filter(arrived_at__gte=start)
        .annotate(hour=TruncHour("arrived_at"))
        .values("hour")
        .annotate(n=Count("id"))
    }
    buckets = [start + timedelta(hours=i) for i in range(24)]
    return [{"label": h.strftime("%I %p").lstrip("0"), "count": counts.get(h, 0)} for h in buckets]


@staff()
def dashboard(request):
    m = request.member
    teams = team_list(request)
    if m.role in ("judge", "mentor"):
        work = my_work(m)
        n = work.count()
        if m.role == "judge":
            done = work.filter(evaluation__submitted_at__isnull=False).count()
            pending = work.filter(evaluation__submitted_at__isnull=True)
            other = pending.filter(evaluation__isnull=False).count()
        else:
            done = work.filter(note_count__gt=0).count()
            pending = work.filter(note_count=0)
            other = work.aggregate(total=Sum("note_count"))["total"] or 0
        return page(
            request,
            "work",
            "Overview",
            "home",
            n=n,
            done=done,
            pending=n - done,
            other=other,
            percent=round(done * 100 / n) if n else 0,
            rows=work,
        )
    visits = request.gate.visits.filter(
        participant__event=m.event, participant__deleted_at__isnull=True
    )
    n = Participant.objects.filter(event=m.event).count()
    present = visits.count()
    team_count = teams.count()
    recent = list(
        visits.select_related("participant", "participant__team").order_by("-arrived_at", "-pk")[:6]
    )
    context = dict(
        n=n,
        present=present,
        waiting=max(0, n - present),
        percent=round(100 * present / n, 1) if n else 0,
        teams=team_count,
        projects=teams.exclude(project="").count(),
        chart=trend(visits),
        recent=recent,
    )
    if m.role == "admin":
        context["ranked"] = results(m)[:5]
        rooms = list(m.event.rooms.annotate(
            total=Count("placements", filter=Q(placements__team__event=m.event))
        ).order_by("-total", "name").values("pk", "name", "total"))
        placed = sum(room["total"] for room in rooms)
        context.update(
            room_count=len(rooms), busiest=rooms[:4], placed=placed,
            unplaced=max(0, team_count - placed),
            pending_projects=max(0, team_count - context["projects"]),
        )
        context["project_percent"] = (
            round(100 * context["projects"] / team_count) if team_count else 0
        )
    else:
        context["waiting_list"] = roster(request).filter(present=False)[:5]
    return page(request, "dashboard", "Overview", "home", **context)


@staff("admin", "coordinator")
def people(request):
    q = request.GET.get("q", "").strip()[:100]
    status = request.GET.get("status")
    records = roster(request)
    if q:
        records = records.filter(
            Q(name__icontains=q) | Q(registration__icontains=q) | Q(team__name__icontains=q)
        )
    if request.GET.get("suggest") == "1":
        suggestions = (
            [
                {
                    "name": person.name,
                    "id": person.registration,
                    "team": person.team.name if person.team else "Unassigned",
                    "present": person.present,
                }
                for person in records[:5]
            ]
            if q
            else []
        )
        return JsonResponse({"matches": suggestions})
    if status in ("present", "waiting"):
        records = records.filter(present=status == "present")
    return page(
        request,
        "people",
        "Participants",
        "people",
        q=q,
        status=status,
        **paginate(request, records),
    )


@staff("admin")
@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit_record(request, kind, pk=None):
    event = request.member.event
    if kind == "team":
        item = get_object_or_404(Team, event=event, pk=pk) if pk else Team(event=event)
        form = TeamForm(
            request.POST if request.method == "POST" else None,
            instance=item,
        )
        nav = "teams"
    else:
        item = (
            get_object_or_404(
                Participant.objects.select_for_update()
                if request.method == "POST"
                else Participant.objects.all(),
                event=event,
                pk=pk,
            )
            if pk
            else Participant(event=event)
        )
        selected = request.GET.get("team", "")
        if not pk and selected.isascii() and selected.isdigit() and len(selected) <= 18:
            item.team = get_object_or_404(Team, event=event, pk=selected)
        form = PersonForm(event, request.POST if request.method == "POST" else None, instance=item)
        nav = "people"
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
                log(request.member, ("Updated " if pk else "Added ") + kind, item)
            if kind == "participant":
                from .member_actions import refresh_roster

                refresh_roster(request.gate)
                if not pk and selected and str(item.team_id) == selected:
                    messages.success(request, f"{item.name} added to the team.")
                    return redirect("team", pk=item.team_id)
            messages.success(request, f"{item.name} saved.")
            return redirect(nav)
        except IntegrityError:
            form.add_error(None, "That team name or registration ID already exists.")
    return page(
        request, "form", ("Edit " if pk else "Add ") + kind, nav, form=form, action="Save " + kind
    )


@staff("admin")
@require_http_methods(["GET", "POST"])
def upload(request):
    if request.method == "POST":
        try:
            count = import_roster(request.member, request.FILES.get("file"))
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
        except IntegrityError:
            messages.error(request, "Roster conflict. No rows were imported.")
        else:
            from .member_actions import refresh_roster

            refresh_roster(request.gate)
            messages.success(request, f"Imported {count:,} participants.")
            return redirect("people")
    return page(request, "upload", "Import roster", "people")


@staff("coordinator")
@require_http_methods(["GET", "POST"])
def roll_call(request):
    gate = request.gate
    if request.method == "POST":
        ids = request.POST.getlist("participant")
        if request.POST.get("checkpoint") != str(gate.pk):
            return JsonResponse(
                {"error": "The checkpoint has changed. Reload the page."}, status=409
            )
        if not 1 <= len(ids) <= MAX_ROLL_CALL or any(
            not (s.isascii() and s.isdigit() and 1 <= len(s) <= 18) for s in ids
        ):
            return JsonResponse({"error": f"Select 1 to {MAX_ROLL_CALL} people."}, status=400)
        try:
            added, existing = mark_present(request.member, gate, [int(s) for s in ids])
        except ValidationError as exc:
            return JsonResponse({"error": exc.messages[0]}, status=400)
        except DatabaseError:
            return JsonResponse(
                {"error": "Save unconfirmed. Check the list and retry."}, status=503
            )
        return JsonResponse({"added": added, "existing": existing})

    roster_key = f"desk-roster:{request.member.event_id}:{gate.pk}"
    snapshot = cache.get(roster_key)
    if snapshot is None or request.GET.get("status") != "1":
        people = list(
            roster(request)
            .order_by("team__name", "registration")
            .values(
                "id",
                "registration",
                "name",
                "team_id",
                "team__name",
                room_name=Case(
                    When(
                        team__placement__room__event=request.member.event,
                        then=F("team__placement__room__name"),
                    ),
                    output_field=CharField(),
                ),
            )
        )
        snapshot = (digest(people), people)
        cache.set(roster_key, snapshot, 5)
    roster_revision, people = snapshot
    present = list(
        gate.visits.filter(
            participant__event=request.member.event, participant__deleted_at__isnull=True
        ).values_list("participant_id", flat=True)
    )
    if request.GET.get("status") == "1":
        result = {
            "checkpoint": gate.pk,
            "present": present,
            "open": gate.is_open,
            "roster_revision": roster_revision,
        }
        if request.GET.get("roster") != roster_revision:
            result["people"] = people
        return JsonResponse(result)
    present_ids = set(present)
    return page(
        request,
        "roll_call",
        "Manual attendance",
        "roll_call",
        attendees=[dict(p, present=p["id"] in present_ids) for p in people],
        roster_revision=roster_revision,
        batch_limit=MAX_ROLL_CALL,
    )


@staff("coordinator")
@require_http_methods(["GET", "POST"])
def manual(request, pk):
    person = get_object_or_404(Participant, pk=pk, event=request.member.event)
    form = ManualForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            _, new = check_in(
                request.member, request.gate, person_id=person.id, **form.cleaned_data
            )
        except ValidationError as exc:
            form.add_error(None, exc.messages[0])
        except DatabaseError:
            form.add_error(None, "Check-in unconfirmed. Retry or use the paper roster.")
        else:
            result = "Checked in" if new else "Already checked in"
            messages.success(request, f"{result} · {person.name} ({person.registration})")
            return redirect("people")
    return page(
        request,
        "form",
        "Manual check-in",
        "people",
        form=form,
        person=person,
        action="Confirm check-in",
    )


@staff("admin", "coordinator")
def attendance(request):
    visits = (
        request.gate.visits.filter(participant__event=request.member.event)
        .select_related("participant", "operator__user")
        .order_by("-arrived_at")
    )
    return page(request, "history", "Attendance", "attendance", **paginate(request, visits))


@staff("admin", "judge", "mentor")
def teams(request):
    q = request.GET.get("q", "").strip()[:100]
    items = (
        team_list(request)
        .select_related("placement__room")
        .annotate(
            size=Count(
                "members",
                filter=Q(members__deleted_at__isnull=True, members__event=request.member.event),
            )
        )
    )
    project_filter = request.GET.get("projects", "")
    if project_filter == "submitted":
        items = items.exclude(project="")
    elif project_filter == "pending":
        items = items.filter(project="")
    if q:
        items = items.filter(
            Q(name__icontains=q)
            | Q(project__icontains=q)
            | Q(track__icontains=q)
            | Q(placement__room__event=request.member.event, placement__room__name__icontains=q)
        )
    return page(
        request,
        "teams",
        "Teams" if request.member.role == "admin" else "My teams",
        "teams",
        q=q,
        project_filter=project_filter,
        **paginate(request, items),
    )


@staff("admin", "judge", "mentor")
@require_http_methods(["GET", "POST"])
def team(request, pk):
    m = request.member
    item = get_object_or_404(team_list(request), pk=pk)
    assignees = item.assignments.filter(staff__event=m.event).select_related(
        "staff__user", "evaluation"
    )
    context = dict(item=item, participants=item.members.filter(event=m.event).order_by("name"))
    data = request.POST if request.method == "POST" else None
    if m.role == "admin":
        available = (
            Membership.objects.filter(
                event=m.event, role__in=("judge", "mentor"), user__is_active=True
            )
            .exclude(pk__in=item.assignments.filter(active=True).values("staff_id"))
            .select_related("user")
        )
        if data is not None:
            staff_id = data.get("staff", "")
            person = (
                get_object_or_404(available, pk=staff_id)
                if staff_id.isascii() and staff_id.isdigit() and len(staff_id) <= 18
                else None
            )
            if not person:
                raise PermissionDenied
            with transaction.atomic():
                person = get_object_or_404(available.select_for_update(of=("self",)), pk=person.pk)
                Assignment.objects.update_or_create(
                    team=item, staff=person, defaults={"active": True}
                )
                log(m, "Assigned staff", f"{person} · {item.name}")
            messages.success(request, "Assignment saved.")
            return redirect("team", pk=pk)
        context.update(
            available=available,
            assignments=assignees,
            notes=MentorNote.objects.filter(assignment__in=assignees).order_by("-created_at"),
        )
    else:
        task = get_object_or_404(assignees, staff=m, active=True)
        if m.role == "judge":
            score = getattr(task, "evaluation", None)
            initial = (
                {
                    field: getattr(score, field)
                    for field in ("innovation", "execution", "impact", "feedback", "version")
                }
                if score
                else {}
            )
            form = ScoreForm(data, initial=initial)
            if data is not None and form.is_valid():
                if data.get("mode") not in ("draft", "submit"):
                    raise PermissionDenied
                final = data["mode"] == "submit"
                try:
                    save_scores(m, task.pk, final=final, **form.cleaned_data)
                except ValidationError as exc:
                    form.add_error(None, exc.messages[0])
                else:
                    messages.success(
                        request, "Scores submitted and locked." if final else "Draft saved."
                    )
                    return redirect("team", pk=pk)
            context.update(
                form=form,
                score=score,
                notes=MentorNote.objects.filter(assignment__in=assignees)
                .select_related("assignment__staff__user")
                .order_by("-created_at"),
            )
        else:
            if data is not None:
                body = data.get("body", "").strip()
                if not 0 < len(body) <= 1200:
                    messages.error(request, "Enter a note of 1 to 1,200 characters.")
                else:
                    with transaction.atomic():
                        MentorNote.objects.create(assignment=task, body=body)
                        log(m, "Added mentoring note", item.name)
                    messages.success(request, "Session note saved.")
                    return redirect("team", pk=pk)
            context["notes"] = task.notes.order_by("-created_at")
    return page(request, "team", item.name, "teams", **context)


@staff("admin")
def audit(request):
    events = (
        Audit.objects.filter(actor__event=request.member.event)
        .select_related("actor__user")
        .order_by("-created_at")
    )
    return page(request, "history", "Activity log", "audit", **paginate(request, events))


@staff("admin")
def rankings(request):
    return page(
        request, "rankings", "Results", "results", **paginate(request, results(request.member))
    )


def csv_safe(value):
    s = str(value)
    if s.lstrip().startswith(("=", "+", "-", "@")) or s.startswith(("\r", "\t", "\n")):
        return "'" + s
    return s


@staff("admin", "coordinator")
def export(request, report):
    out = io.StringIO()
    writer = csv.writer(out)
    if report == "results" and request.member.role == "admin":
        writer.writerow(["Team", "Track", "Reviews", "Average / 30"])
        for r in results(request.member):
            writer.writerow(
                [csv_safe(r["name"]), csv_safe(r["track"]), r["reviews"], round(r["score"], 2)]
            )
    elif report in ("attendance", "paper"):
        records = roster(request)
        if report == "paper":
            writer.writerow(
                [
                    "Team",
                    "Registration",
                    "Name",
                    "Checkpoint",
                    "Status at export",
                    "Arrival IST",
                    "Operator",
                ]
            )
            for p in records.order_by("team__name", "registration"):
                writer.writerow(
                    [
                        csv_safe(p.team or "Unassigned"),
                        csv_safe(p.registration),
                        csv_safe(p.name),
                        csv_safe(request.gate.name),
                        "Present" if p.present else "Waiting",
                        "",
                        "",
                    ]
                )
        else:
            writer.writerow(
                ["Registration", "Name", "Team", "Status", "Method", "Arrival IST", "Recorded IST"]
            )
            visits = {v.participant_id: v for v in request.gate.visits.all()}
            for p in records:
                visit = visits.get(p.id)
                writer.writerow(
                    [
                        csv_safe(p.registration),
                        csv_safe(p.name),
                        csv_safe(p.team or ""),
                        "Present" if visit else "Waiting",
                        visit.method if visit else "",
                        timezone.localtime(visit.arrived_at).isoformat() if visit else "",
                        timezone.localtime(visit.recorded_at).isoformat() if visit else "",
                    ]
                )
    else:
        raise PermissionDenied
    response = HttpResponse("\ufeff" + out.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="shasthra-{report}.csv"'
    return response
