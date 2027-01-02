"""Room planning, privacy, concurrency and portal integration."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connections
from django.test import (
    Client,
    TestCase,
    TransactionTestCase,
    override_settings,
    skipUnlessDBFeature,
)
from django.urls import reverse

from .models import Assignment, Membership, Room, RoomDuty, Team, TeamRoom
from .test_member_actions import perform
from .test_staff_google import OPTIONS
from .tests import fixture


def path(room):
    return reverse("room_edit", args=[room.pk])


def plan(client, room, **fields):
    proof = client.get(path(room)).context["proof"]
    return {
        "proof": proof,
        "complete": "yes",
        "name": room.name,
        "location": room.location,
        **fields,
    }


@override_settings(**OPTIONS)
class RoomTests(TestCase):
    def setUp(self):
        cache.clear()
        fixture(self)
        self.client.force_login(self.admin.user)
        self.lab = Room.objects.create(event=self.event, name="North Lab", location="B wing")
        self.hall = Room.objects.create(event=self.event, name="Blue Hall")
        self.fields = dict(
            teams=[self.team.pk], coordinators=[self.coordinator.pk], mentors=[self.mentor.pk]
        )

    def save(self, room, **fields):
        data = plan(self.client, room, **fields)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(path(room), data)

    def test_room_name_unique_inside_event(self):
        response = self.client.post("/rooms/add/", {"name": "  Studio  "})
        new = Room.objects.get(name="Studio")
        self.assertRedirects(response, path(new))
        self.assertContains(self.client.post("/rooms/add/", {"name": "studio"}), "already exists")
        Room.objects.create(event=self.other, name=new.name)

    def test_transfers_require_confirmation_and_keep_mentor_in_both(self):
        self.assertRedirects(self.save(self.lab, **self.fields), "/rooms/")
        self.assertContains(self.save(self.hall, **self.fields), "Confirm moving", status_code=409)
        self.assertEqual(TeamRoom.objects.get().room, self.lab)
        self.assertEqual(RoomDuty.objects.count(), 2)
        self.assertRedirects(self.save(self.hall, **self.fields, move="yes"), "/rooms/")
        self.assertEqual(TeamRoom.objects.get().room, self.hall)
        self.assertEqual(RoomDuty.objects.get(staff=self.coordinator).room, self.hall)
        self.assertEqual(
            set(self.mentor.room_duties.values_list("room_id", flat=True)),
            {self.lab.pk, self.hall.pk},
        )
        self.assertRedirects(self.save(self.hall), "/rooms/")
        self.assertEqual(RoomDuty.objects.get().staff, self.mentor)
        self.assertFalse(TeamRoom.objects.exists())
        self.assertTrue(Team.objects.filter(pk=self.team.pk).exists())

    def test_csrf_role_and_event_boundaries(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.admin.user)
        data = plan(self.client, self.lab, **self.fields)
        self.assertEqual(strict.post(path(self.lab), data).status_code, 403)
        foreign = Team.objects.create(event=self.other, name="Other team")
        external = Room.objects.create(event=self.other, name="Elsewhere")
        self.assertEqual(self.client.get(path(external)).status_code, 404)
        for injected in (
            {"teams": [foreign.pk]},
            {"mentors": [self.judge.pk]},
            {"coordinators": [self.mentor.pk]},
        ):
            self.assertEqual(
                self.client.post(path(self.lab), {**data, **injected}).status_code, 403
            )
        for staff in (self.judge, self.mentor, self.coordinator):
            self.client.force_login(staff.user)
            self.assertEqual(
                self.client.get("/rooms/").status_code, 403 if staff == self.judge else 200
            )
            self.assertEqual(self.client.post(path(self.lab), data).status_code, 403)
            self.assertEqual(self.client.post("/rooms/add/", {"name": "Denied"}).status_code, 403)
        self.assertFalse(TeamRoom.objects.exists())
        self.assertFalse(RoomDuty.objects.exists())

    def test_mentor_duty_never_grants_project_access(self):
        hidden = Team.objects.create(
            event=self.event, name="Orbit", project="Private project contents"
        )
        self.save(self.lab, teams=[hidden.pk], mentors=[self.mentor.pk])
        self.client.force_login(self.mentor.user)
        response = self.client.get("/rooms/")
        self.assertContains(response, hidden.name)
        for value in (hidden.project, self.hall.name, self.team.name, "Manage"):
            self.assertNotContains(response, value)
        self.assertFalse(Assignment.objects.filter(team=hidden).exists())
        self.assertIn(self.client.get(reverse("team", args=[hidden.pk])).status_code, (403, 404))

    def test_participant_sees_only_own_room_and_change_notification(self):
        self.team.login_user = User.objects.create_user("portal-team")
        self.team.save()
        participant = Client()
        participant.force_login(self.team.login_user)
        previous = participant.get("/live/")["ETag"]
        self.assertContains(participant.get("/my-team/"), "Awaiting room assignment")
        self.assertEqual(participant.get("/rooms/").status_code, 403)
        self.save(self.lab, **self.fields)
        self.assertEqual(participant.get("/live/", HTTP_IF_NONE_MATCH=previous).status_code, 200)
        response = participant.get("/my-team/")
        self.assertContains(response, self.lab.name)
        self.assertContains(response, self.lab.location)
        self.assertNotContains(response, self.hall.name)

    def test_coordinator_attendance_roster(self):
        desk = Client()
        desk.force_login(self.coordinator.user)
        route = "/attendance/manual/?status=1"
        old = desk.get(route).json()["roster_revision"]
        self.save(self.lab, **self.fields)
        snapshot = desk.get(route + "&roster=" + old).json()
        self.assertEqual(snapshot["people"][0]["room_name"], self.lab.name)
        self.assertContains(desk.get("/"), self.lab.name)
        self.assertNotContains(desk.get("/rooms/"), self.hall.name)

    def test_stale_or_incomplete_form_cannot_overwrite(self):
        data = plan(self.client, self.lab)
        self.save(self.lab, **self.fields)
        self.assertEqual(self.client.post(path(self.lab), data).status_code, 409)
        self.assertEqual(self.save(self.lab, complete="").status_code, 409)
        self.assertEqual(self.save(self.lab, name=self.hall.name).status_code, 409)
        self.assertEqual(TeamRoom.objects.get().room, self.lab)
        self.assertEqual(RoomDuty.objects.count(), 2)

    def test_safe_room_deletion(self):
        self.save(self.lab, **self.fields)
        self.assertEqual(
            self.save(self.lab, action="delete", confirm_name=self.lab.name).status_code, 409
        )
        self.assertEqual(
            self.save(self.hall, action="delete", confirm_name="wrong").status_code, 409
        )
        self.assertRedirects(
            self.save(self.hall, action="delete", confirm_name=self.hall.name), "/rooms/"
        )
        self.assertEqual(Room.objects.get(), self.lab)

    def test_removed_member_and_team_leave_no_room_access(self):
        self.save(self.lab, **self.fields)
        self.assertRedirects(perform(self.client, self.mentor), "/accounts/")
        self.assertEqual(RoomDuty.objects.get().staff, self.coordinator)
        url = reverse("delete_team", args=[self.team.pk])
        proof = self.client.get(url).context["proof"]
        response = self.client.post(url, {"proof": proof, "team_name": self.team.name})
        self.assertRedirects(response, "/teams/")
        self.assertFalse(TeamRoom.objects.exists())
        self.assertEqual(RoomDuty.objects.get().room, self.lab)

    def test_packed_roster_does_not_need_a_higher_form_limit(self):
        Team.objects.bulk_create([Team(event=self.event, name=f"Team {n}") for n in range(419)])
        ids = Team.objects.filter(event=self.event).values_list("pk", flat=True)
        self.assertRedirects(self.save(self.lab, teams=",".join(map(str, ids))), "/rooms/")
        self.assertEqual(self.lab.placements.count(), 420)

    def test_hosted_google_client_cannot_be_overwritten(self):
        page = self.client.get("/event/settings/")
        self.assertContains(page, OPTIONS["GOOGLE_CLIENT_ID"])
        self.assertContains(page, "Configured")
        self.assertNotContains(page, 'name="google_client_id"')
        data = {
            "google_client_id": "bad.apps.googleusercontent.com",
            "name": "Door",
            "opens": "2027-01-01T09:00",
            "closes": "2027-01-01T18:00",
            "announcement": "Welcome",
        }
        self.assertEqual(self.client.post("/event/settings/", data).status_code, 302)
        self.event.refresh_from_db()
        self.assertEqual(self.event.announcement, "Welcome")
        self.assertFalse(self.event.google_client_id)
        with override_settings(GOOGLE_CLIENT_ID=""):
            self.assertContains(self.client.get("/event/settings/"), 'name="google_client_id"')


@override_settings(**OPTIONS)
class ConcurrentRoomTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update_nowait")
    def test_two_admins_placing_same_team(self):
        cache.clear()
        fixture(self)
        barrier = Barrier(2)
        admins = [
            self.admin,
            Membership.objects.create(
                user=User.objects.create_user("admin2"), role="admin", event=self.event
            ),
        ]
        work = []
        for actor in admins:
            room = Room.objects.create(event=self.event, name=actor.user.username)
            client = Client()
            client.force_login(actor.user)
            work.append((client, path(room), plan(client, room, teams=[self.team.pk])))

        def submit(item):
            client, url, data = item
            try:
                barrier.wait(timeout=10)
                return client.post(url, data).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(submit, work)), [302, 409])
        self.assertEqual(TeamRoom.objects.count(), 1)
