from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import path

from operations import controls as c
from operations import member_actions as ma
from operations import portals as p
from operations import rooms
from operations import views as v
from operations.hosting import health
from operations.live import status as live_status
from operations.team_removal import delete_team

urlpatterns = [
    path("healthz/", health, name="health"),
    path("live/", live_status, name="live_status"),
    path("manage/", admin.site.urls),
    path("login/", p.welcome, name="login"),
    path("login/<str:kind>/", p.sign_in, name="sign_in"),
    path("register/", p.join, name="join"),
    path("activate-team/", p.activate_team, name="activate_team"),
    path("google/<str:purpose>/", p.google, name="google"),
    path("my-account/", p.profile, name="profile"),
    path("my-team/", p.team_space, name="team_space"),
    path("project/<int:pk>/", p.project, name="project"),
    path("project/<int:pk>/download/", p.project_file, name="project_file"),
    path("members/<str:kind>/deleted/", ma.deleted, name="deleted_members"),
    path("members/<str:kind>/<int:pk>/<str:action>/", ma.change, name="member_action"),
    path("accounts/", c.accounts, name="accounts"),
    path("accounts/google/", c.new_google_staff, name="new_google_staff"),
    path("accounts/new/", c.account, name="new_account"),
    path("accounts/staff/<int:pk>/", c.account, name="account"),
    path("accounts/team/<int:pk>/", c.team_access, name="team_access"),
    path("event/settings/", c.settings_view, name="settings"),
    path("assignments/<int:pk>/<str:operation>/", c.assignment_action, name="assignment_action"),
    path("participants/<int:pk>/edit/", v.edit_record, {"kind": "participant"}, name="edit_person"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("", v.dashboard, name="dashboard"),
    path("participants/", v.people, name="people"),
    path("participants/add/", v.edit_record, {"kind": "participant"}, name="add_person"),
    path("participants/import/", v.upload, name="upload"),
    path("participants/<int:pk>/check-in/", v.manual, name="manual"),
    path("attendance/manual/", v.roll_call, name="roll_call"),
    path("attendance/", v.attendance, name="attendance"),
    path("rooms/", rooms.directory, name="rooms"),
    path("rooms/add/", rooms.create, name="room_create"),
    path("rooms/<int:pk>/", rooms.edit, name="room_edit"),
    path("teams/", v.teams, name="teams"),
    path("teams/<int:pk>/delete/", delete_team, name="delete_team"),
    path("teams/add/", v.edit_record, {"kind": "team"}, name="add_team"),
    path("teams/<int:pk>/", v.team, name="team"),
    path("teams/<int:pk>/edit/", v.edit_record, {"kind": "team"}, name="edit_team"),
    path("results/", v.rankings, name="rankings"),
    path("activity/", v.audit, name="audit"),
    path("download/<str:report>/", v.export, name="export"),
]
