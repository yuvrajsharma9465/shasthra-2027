from django.contrib import admin

from .models import (
    Assignment,
    Attendance,
    Checkpoint,
    Evaluation,
    Event,
    Membership,
    MentorNote,
    Participant,
    Team,
)

admin.site.site_header = "Shasthra 2027 · Owner console"
admin.site.index_title = "Owner console"
admin.site.register(Event)


class FixedRelationsAdmin(admin.ModelAdmin):
    """Keep referenced records in the event where they were created."""

    fixed_fields = ("event",)

    def get_readonly_fields(self, request, obj=None):
        return self.fixed_fields if obj else ()


@admin.register(Membership)
class MembershipAdmin(FixedRelationsAdmin):
    list_display = ("user", "role", "event")
    fixed_fields = ("event", "user", "role")
    search_fields = ("user__username", "user__email")
    list_filter = ("role", "event")


@admin.register(Assignment)
class AssignmentAdmin(FixedRelationsAdmin):
    fixed_fields = ("team", "staff")


admin.site.register([Participant, Checkpoint], FixedRelationsAdmin)


@admin.register(Team)
class TeamAdmin(FixedRelationsAdmin):
    exclude = ("project_file",)
    search_fields = ("name", "project")
    list_display = ("name", "track", "event")
    list_filter = ("event",)


@admin.register(Evaluation, MentorNote)
class ReviewAdmin(FixedRelationsAdmin):
    fixed_fields = ("assignment",)


@admin.register(Attendance)
class AttendanceAdmin(FixedRelationsAdmin):
    fixed_fields = ("participant", "checkpoint", "operator", "method")

    def has_add_permission(self, request):
        return False
