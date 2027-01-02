from concurrent.futures import ThreadPoolExecutor
from threading import Event

from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from .hosting import CapacityMiddleware, health


@override_settings(SHASTHRA_AUTH_CAPACITY=1, SHASTHRA_STAFF_GATE=True)
class CapacityTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_probe_is_minimal_and_private(self):
        response = health(self.factory.get("/healthz/"))
        self.assertEqual(response.status_code, 204)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(health(self.factory.post("/healthz/")).status_code, 405)

    def test_owner_entry(self):
        mw = CapacityMiddleware(lambda request: HttpResponse("owner"))
        req = self.factory.get("/manage/")
        req.user = AnonymousUser()
        self.assertEqual(mw(req).url, "/login/staff/")
        self.assertEqual(mw(self.factory.get("/manage/login/")).status_code, 302)

    def test_login_load_leaves_other_routes_open(self):
        started, release = Event(), Event()

        def respond(request):
            if request.path == "/login/team/":
                started.set()
                release.wait(5)
            return HttpResponse("ok")

        mw = CapacityMiddleware(respond)
        with ThreadPoolExecutor(1) as workers:
            first = workers.submit(mw, self.factory.post("/login/team/"))
            try:
                self.assertTrue(started.wait(3))
                for path in ("/google/staff/", "/login/team/", "/register/"):
                    response = mw(self.factory.post(path))
                    self.assertEqual(response.status_code, 429)
                    self.assertIn("Retry-After", response)
                for path in ("/live/", "/attendance/manual/", "/my-team/"):
                    self.assertEqual(mw(self.factory.get(path)).status_code, 200)
            finally:
                release.set()
            self.assertEqual(first.result().status_code, 200)
            self.assertEqual(mw(self.factory.post("/login/team/")).status_code, 200)

    def test_capacity_recovers_after_exception(self):
        def fail(request):
            if request.path == "/register/":
                raise ValueError
            return HttpResponse("ok")

        mw = CapacityMiddleware(fail)
        with self.assertRaises(ValueError):
            mw(self.factory.post("/register/"))
        self.assertEqual(mw(self.factory.post("/login/staff/")).status_code, 200)
