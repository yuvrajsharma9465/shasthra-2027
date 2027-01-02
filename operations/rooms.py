"""Event rooms are a seating plan, independent of project permissions."""

from collections import defaultdict
from functools import partial

from django import forms
from django.contrib import messages
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from .access import staff, valid_staff_session
from .live import digest
from .member_actions import refresh_roster
from .models import Membership, Room, RoomDuty, Team, TeamRoom
from .services import log

SALT = "s27.rooms.edit"
ROLES = ("mentor", "coordinator")


class RoomForm(forms.Form):
    name = forms.CharField(
        label="Room name",
        max_length=60,
        widget=forms.TextInput(attrs={"placeholder": "e.g. Lab 204"}),
    )
    location = forms.CharField(
        label="Location (optional)",
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "e.g. Block B · Second floor"}),
    )


def visible_rooms(member):
    rooms = Room.objects.filter(event_id=member.event_id)
    if member.role == "admin":
        return rooms
    if member.role in ROLES:
        return rooms.filter(duties__staff=member, duties__role=member.role)
    return rooms.none()


def active_duties(event_id):
    return RoomDuty.objects.filter(
        room__event_id=event_id,
        staff__event_id=event_id,
        staff__deleted_at=None,
        staff__user__is_active=True,
        role=F("staff__role"),
    )


def room_cards(rooms, event_id):
    cards = {room.pk: room for room in rooms}
    for room in cards.values():
        room.teams, room.mentors, room.coordinators = [], [], []
        room.participants = 0
    if cards:
        teams = (
            Team.objects.filter(event_id=event_id, placement__room_id__in=cards)
            .annotate(
                room_id=F("placement__room_id"),
                size=Count(
                    "members", filter=Q(members__event_id=event_id, members__deleted_at=None)
                ),
            )
            .order_by("name", "pk")
            .values("pk", "name", "size", "room_id")
        )
        for team in teams:
            row = cards[team["room_id"]]
            row.teams.append(team)
            row.participants += team["size"]
        duties = (
            active_duties(event_id)
            .filter(room_id__in=cards)
            .select_related("staff__user")
            .order_by("staff__user__first_name", "staff__user__username")
        )
        for duty in duties:
            user = duty.staff.user
            target = cards[duty.room_id]
            names = target.mentors if duty.role == "mentor" else target.coordinators
            names.append(user.get_full_name() or user.username)
    return list(cards.values())


def editor(member, pk):
    proof_data = [member.event_id, member.pk, member.access_version, pk]
    rooms = Room.objects.filter(event_id=member.event_id)
    room = get_object_or_404(rooms, pk=pk)
    proof_data.append([room.name, room.location])
    locations = dict(rooms.values_list("pk", "name"))
    placements = dict(
        TeamRoom.objects.filter(
            team__event_id=member.event_id, room__event_id=member.event_id
        ).values_list("team_id", "room_id")
    )
    duties = defaultdict(list)
    for who, where in (
        active_duties(member.event_id).order_by("room_id").values_list("staff_id", "room_id")
    ):
        duties[who].append(where)
    groups = {"teams": [], "mentors": [], "coordinators": []}

    def option(group, key, label, subtitle, assigned):
        selected = pk in assigned
        elsewhere = [locations.get(i, "Another room") for i in assigned if i != pk]
        moves = bool(elsewhere) and group != "mentors"
        groups[group].append(
            {
                "pk": key,
                "name": label,
                "subtitle": subtitle,
                "selected": selected,
                "other": ", ".join(elsewhere),
                "moves": moves,
            }
        )
        if selected or moves:
            proof_data.append([group, key, label, assigned])

    for key, name, track in (
        Team.objects.filter(event_id=member.event_id)
        .order_by("name", "pk")
        .values_list("pk", "name", "track")
    ):
        option("teams", key, name, track, [placements[key]] if key in placements else [])
    people = (
        Membership.objects.filter(event_id=member.event_id, role__in=ROLES, user__is_active=True)
        .select_related("user")
        .order_by("user__first_name", "pk")
    )
    for person in people:
        user = person.user
        option(
            person.role + "s",
            person.pk,
            user.get_full_name() or user.username,
            user.username if user.get_full_name() else person.get_role_display(),
            duties[person.pk],
        )
    return room, groups, digest(proof_data)


def lock_admin(request, *, nowait=True):
    actor = get_object_or_404(
        Membership.objects.select_for_update(nowait=nowait, of=("self",)),
        pk=request.member.pk,
        event_id=request.member.event_id,
        event__active=True,
        user=request.user,
        user__is_active=True,
        role="admin",
    )
    if not valid_staff_session(request, actor):
        raise PermissionDenied
    return actor


def changed(request, actor, room, action, affected_teams=(), affected_staff=()):
    log(
        actor,
        action,
        f"Room #{room.pk} · {room.name} · {len(affected_teams)} teams · {len(affected_staff)} staff involved",
    )
    refresh_roster(request.gate)
    keys = [f"live:v1:{actor.event_id}:participant:{pk}" for pk in affected_teams]
    keys.extend(f"live:v1:{actor.event_id}:mentor:{pk}" for pk in affected_staff)
    if keys:
        transaction.on_commit(partial(cache.delete_many, keys), robust=True)


@staff("admin", "mentor", "coordinator")
@require_GET
def directory(request):
    actor = request.member
    cards = room_cards(visible_rooms(actor), actor.event_id)
    data = dict(
        title="Rooms" if actor.role == "admin" else "My rooms",
        nav="room_list",
        rooms=cards,
        placed=sum(len(r.teams) for r in cards),
        people=sum(r.participants for r in cards),
    )
    if actor.role == "admin":
        data["waiting"] = list(
            Team.objects.filter(event=actor.event, placement__isnull=True)
            .order_by("name")
            .values("pk", "name")
        )
    return render(request, "rooms.html", data)


@staff("admin")
@require_http_methods(["GET", "POST"])
def create(request):
    form = RoomForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        try:
            with transaction.atomic():
                actor = lock_admin(request, nowait=False)
                room = Room.objects.create(event_id=actor.event_id, **form.cleaned_data)
                changed(request, actor, room, "Created room")
        except IntegrityError:
            form.add_error("name", "A room with this name already exists.")
        else:
            messages.success(request, "Room created. Select teams and staff below.")
            return redirect("room_edit", pk=room.pk)
    return render(request, "room_edit.html", dict(title="Add room", nav="rooms", form=form))


def selection(request, groups):
    if request.POST.get("complete") != "yes":
        raise ValidationError("Incomplete selection. Reload this room before saving.")
    result = {}
    for key, choices in groups.items():
        raw = [v for chunk in request.POST.getlist(key) for v in chunk.split(",")]
        if len(raw) > 5000 or any(not v.isascii() or not v.isdecimal() or len(v) > 19 for v in raw):
            raise ValidationError("Invalid selection.")
        chosen = {int(v) for v in raw}
        if not chosen.issubset({c["pk"] for c in choices}):
            raise PermissionDenied
        if (
            any(c["moves"] and c["pk"] in chosen for c in choices)
            and request.POST.get("move") != "yes"
        ):
            raise ValidationError(
                "Confirm moving the selected teams or coordinators from their current rooms."
            )
        before = {c["pk"] for c in choices if c["selected"]}
        result[key] = (chosen, chosen - before, before - chosen)
    return result


@transaction.atomic
def save(request, pk, values):
    actor = lock_admin(request)
    # Serialize only room editors in this event, independently of login and scoring.
    list(
        Room.objects.select_for_update(nowait=True)
        .filter(event_id=actor.event_id)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    room, groups, current = editor(actor, pk)
    try:
        proof = signing.loads(request.POST.get("proof", ""), salt=SALT, max_age=3600)
    except signing.BadSignature:
        raise ValidationError("Review expired. Reopen this room and try again.") from None
    if proof != current:
        raise ValidationError(
            "The room plan changed. Reopen this room to review the latest assignments."
        )
    event = actor.event_id
    if request.POST.get("action") == "delete":
        if (
            room.placements.exists()
            or room.duties.exists()
            or request.POST.get("confirm_name") != room.name
        ):
            raise ValidationError("Only empty rooms can be removed. Enter the exact room name.")
        changed(request, actor, room, "Deleted empty room")
        room.delete()
        return "Room removed."
    updates = selection(request, groups)
    selected, add, remove = updates["teams"]
    # Lock changed targets, never the whole event roster.
    teams = Team.objects.select_for_update(nowait=True).filter(event_id=event, pk__in=add | remove)
    if set(teams.values_list("pk", flat=True)) != add | remove:
        raise ValidationError("A team has changed. Refresh before saving.")
    affected = set()
    for role in ROLES:
        assigned, new, dropped = updates[role + "s"]
        members = Membership.objects.select_for_update(nowait=True, of=("self",)).filter(
            event_id=event, pk__in=new | dropped, role=role, user__is_active=True
        )
        if set(members.values_list("pk", flat=True)) != new | dropped:
            raise ValidationError("Staff access has changed. Refresh before saving.")
        if role == "coordinator":
            RoomDuty.objects.filter(room__event_id=event, staff_id__in=new, role=role).delete()
        RoomDuty.objects.filter(room=room, staff_id__in=dropped, role=role).delete()
        RoomDuty.objects.bulk_create([RoomDuty(room=room, staff_id=k, role=role) for k in new])
        affected.update(assigned | dropped)
    TeamRoom.objects.filter(room=room, team_id__in=remove).delete()
    TeamRoom.objects.filter(room__event_id=event, team_id__in=add).update(room=room)
    moved = set(
        TeamRoom.objects.filter(team_id__in=add, room=room).values_list("team_id", flat=True)
    )
    TeamRoom.objects.bulk_create([TeamRoom(team_id=t, room=room) for t in add - moved])
    room.name, room.location = values["name"], values["location"]
    room.save(update_fields=["name", "location"])
    changed(request, actor, room, "Updated room", selected | remove, affected)
    return f"{room.name} saved with {len(selected)} teams."


@staff("admin")
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    if request.method == "POST":
        form = RoomForm(request.POST)
        deleting = request.POST.get("action") == "delete"
        if deleting or form.is_valid():
            try:
                notice = save(request, pk, {} if deleting else form.cleaned_data)
            except ValidationError as exc:
                error = exc.messages[0]
            except IntegrityError:
                error = "A room name or assignment conflicts with another entry. Check the plan and try again."
            except OperationalError as exc:
                if getattr(exc.__cause__, "sqlstate", None) not in {"55P03", "40P01"}:
                    raise
                error = "Another change is in progress. Refresh before saving."
            else:
                messages.success(request, notice)
                return redirect("rooms")
        else:
            error = "Enter a valid room name and location."
        return render(
            request,
            "room_edit.html",
            dict(title="Room not saved", nav="rooms", error=error, review_id=pk),
            status=409,
        )
    room, groups, proof = editor(request.member, pk)
    form = RoomForm(initial={"name": room.name, "location": room.location})
    return render(
        request,
        "room_edit.html",
        dict(
            title=room.name,
            nav="rooms",
            room=room,
            form=form,
            groups=groups,
            proof=signing.dumps(proof, salt=SALT),
            empty=not any(c["selected"] for options in groups.values() for c in options),
        ),
    )
